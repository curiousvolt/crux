// Stage 7 to 11: the Qwen3 model, its key-value cache, and choosing the next token.
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <random>
#include <string>
#include <vector>

#include "gguf.hpp"
#include "kernels.hpp"

namespace llm {

struct Config {
    int n_layer = 0, dim = 0, ffn = 0, n_head = 0, n_kv_head = 0, head_dim = 0, vocab = 0;
    float eps = 1e-6f, theta = 1e6f;
    int q_dim() const { return n_head * head_dim; }
    int kv_dim() const { return n_kv_head * head_dim; }
};

struct Layer {
    const BlockQ8_0 *wq = nullptr, *wk = nullptr, *wv = nullptr, *wo = nullptr;
    const BlockQ8_0 *w_gate = nullptr, *w_up = nullptr, *w_down = nullptr;
    std::vector<float> attn_norm, ffn_norm, q_norm, k_norm;
    std::vector<float> k_cache, v_cache;  // one row of kv_dim per position
};

// The model keeps pointers into the file's memory map: the Gguf must outlive the Model.
class Model {
public:
    explicit Model(const Gguf& g) {
        std::string arch = g.need("general.architecture").s;
        if (arch != "qwen3") throw std::runtime_error("this engine runs qwen3 models; this file is " + arch);
        auto key = [&](const char* k) { return arch + "." + k; };
        c.n_layer = (int)g.get_uint(key("block_count"));
        c.dim = (int)g.get_uint(key("embedding_length"));
        c.ffn = (int)g.get_uint(key("feed_forward_length"));
        c.n_head = (int)g.get_uint(key("attention.head_count"));
        c.n_kv_head = (int)g.get_uint(key("attention.head_count_kv"));
        c.head_dim = (int)g.get_uint(key("attention.key_length"));
        c.eps = (float)g.get_float(key("attention.layer_norm_rms_epsilon"));
        c.theta = (float)g.get_float(key("rope.freq_base"));
        if (c.n_kv_head <= 0 || c.n_head % c.n_kv_head != 0)
            throw std::runtime_error("the query heads must be a whole multiple of the key-value heads");
        if (c.dim % 32 || c.ffn % 32 || c.q_dim() % 32)
            throw std::runtime_error("the model's widths must be multiples of 32 for q8_0 rows");
        embed_ = &g.need_tensor("token_embd.weight");
        c.vocab = (int)embed_->rows();
        out_norm_ = floats(g, "output_norm.weight");
        const TensorInfo* out = g.tensor("output.weight");
        output_ = q8(out ? *out : *embed_, c.dim, c.vocab);  // Qwen3-0.6B ties the output to the embedding table
        layers_.resize(c.n_layer);
        for (int l = 0; l < c.n_layer; ++l) {
            std::string p = "blk." + std::to_string(l) + ".";
            Layer& L = layers_[l];
            L.wq = q8(g.need_tensor(p + "attn_q.weight"), c.dim, c.q_dim());
            L.wk = q8(g.need_tensor(p + "attn_k.weight"), c.dim, c.kv_dim());
            L.wv = q8(g.need_tensor(p + "attn_v.weight"), c.dim, c.kv_dim());
            L.wo = q8(g.need_tensor(p + "attn_output.weight"), c.q_dim(), c.dim);
            L.w_gate = q8(g.need_tensor(p + "ffn_gate.weight"), c.dim, c.ffn);
            L.w_up = q8(g.need_tensor(p + "ffn_up.weight"), c.dim, c.ffn);
            L.w_down = q8(g.need_tensor(p + "ffn_down.weight"), c.ffn, c.dim);
            L.attn_norm = floats(g, p + "attn_norm.weight");
            L.ffn_norm = floats(g, p + "ffn_norm.weight");
            L.q_norm = floats(g, p + "attn_q_norm.weight");
            L.k_norm = floats(g, p + "attn_k_norm.weight");
        }
    }

    Config c;
    int pos() const { return pos_; }
    // Forget every position from n on, so the cache can be reused for a prompt that shares its first n tokens.
    void truncate(int n) {
        pos_ = std::min(pos_, n);
        for (Layer& L : layers_) {
            L.k_cache.resize((std::size_t)pos_ * c.kv_dim());
            L.v_cache.resize((std::size_t)pos_ * c.kv_dim());
        }
    }

    // Runs tokens through the model at positions pos() .. pos()+n-1 and adds them to the cache.
    // stop_after: run only that many layers (for checking). logits_for: "last", "all" or "none".
    // Returns the hidden states (n * dim) after the last layer run, or the logits (rows of vocab).
    std::vector<float> forward(const std::vector<int>& tokens, const std::string& logits_for = "last",
                               int stop_after = -1) {
        const int T = (int)tokens.size();
        const int D = c.dim;
        if (T == 0) return {};
        if (T > 1 && logits_for == "last" && stop_after < 0) {
            std::vector<float> l;
            for (int tok : tokens) l = forward({tok}, "last", -1);
            return l;
        }
        for (int id : tokens)
            if (id < 0 || id >= c.vocab)
                throw std::runtime_error("token id " + std::to_string(id) + " is outside the vocabulary (0.." +
                                         std::to_string(c.vocab - 1) + ")");
        std::vector<float> x((std::size_t)T * D), h((std::size_t)T * D);
        for (int t = 0; t < T; ++t) dequantize_row(*embed_, tokens[t], x.data() + (std::size_t)t * D);
        int layers = stop_after < 0 ? c.n_layer : std::min(stop_after, c.n_layer);
        std::vector<float> q((std::size_t)T * c.q_dim()), k((std::size_t)T * c.kv_dim()),
            v((std::size_t)T * c.kv_dim()), att((std::size_t)T * c.q_dim()), o((std::size_t)T * D),
            gate((std::size_t)T * c.ffn), up((std::size_t)T * c.ffn);
        for (int l = 0; l < layers; ++l) {
            Layer& L = layers_[l];
            for (int t = 0; t < T; ++t)
                rmsnorm(h.data() + (std::size_t)t * D, x.data() + (std::size_t)t * D, L.attn_norm.data(), D, c.eps);
            matmul(q.data(), L.wq, h.data(), T, c.q_dim(), D);
            matmul(k.data(), L.wk, h.data(), T, c.kv_dim(), D);
            matmul(v.data(), L.wv, h.data(), T, c.kv_dim(), D);
            for (int t = 0; t < T; ++t) {
                int p = pos_ + t;
                for (int hh = 0; hh < c.n_head; ++hh) {
                    float* qh = q.data() + (std::size_t)t * c.q_dim() + hh * c.head_dim;
                    rmsnorm(qh, qh, L.q_norm.data(), c.head_dim, c.eps);
                    rope(qh, c.head_dim, p, c.theta);
                }
                for (int hh = 0; hh < c.n_kv_head; ++hh) {
                    float* kh = k.data() + (std::size_t)t * c.kv_dim() + hh * c.head_dim;
                    rmsnorm(kh, kh, L.k_norm.data(), c.head_dim, c.eps);
                    rope(kh, c.head_dim, p, c.theta);
                }
            }
            L.k_cache.insert(L.k_cache.end(), k.begin(), k.end());
            L.v_cache.insert(L.v_cache.end(), v.begin(), v.end());
            // Every (token, head) pair is independent: share them between threads.
            ThreadPool::get().parallel_for(T * c.n_head, [&](int b, int e) {
                for (int j = b; j < e; ++j) {
                    int t = j / c.n_head, hh = j % c.n_head;
                    attention_head(att.data() + (std::size_t)t * c.q_dim() + hh * c.head_dim,
                                   q.data() + (std::size_t)t * c.q_dim() + hh * c.head_dim,
                                   L.k_cache.data(), L.v_cache.data(), pos_ + t + 1, hh);
                }
            });
            matmul(o.data(), L.wo, att.data(), T, D, c.q_dim());
            for (std::size_t j = 0; j < x.size(); ++j) x[j] += o[j];
            for (int t = 0; t < T; ++t)
                rmsnorm(h.data() + (std::size_t)t * D, x.data() + (std::size_t)t * D, L.ffn_norm.data(), D, c.eps);
            matmul(gate.data(), L.w_gate, h.data(), T, c.ffn, D);
            matmul(up.data(), L.w_up, h.data(), T, c.ffn, D);
            for (std::size_t j = 0; j < gate.size(); ++j) gate[j] = silu(gate[j]) * up[j];
            matmul(o.data(), L.w_down, gate.data(), T, D, c.ffn);
            for (std::size_t j = 0; j < x.size(); ++j) x[j] += o[j];
        }
        if (stop_after >= 0) {  // a checking run: give back the hidden states and leave the cache as it was
            truncate(pos_);
            return x;
        }
        pos_ += T;
        if (logits_for == "none") return {};
        int first = logits_for == "all" ? 0 : T - 1;
        int n = T - first;
        for (int t = first; t < T; ++t)
            rmsnorm(h.data() + (std::size_t)(t - first) * D, x.data() + (std::size_t)t * D, out_norm_.data(), D, c.eps);
        std::vector<float> logits((std::size_t)n * c.vocab);
        matmul(logits.data(), output_, h.data(), n, c.vocab, D);
        return logits;
    }

private:
    const TensorInfo* embed_ = nullptr;
    const BlockQ8_0* output_ = nullptr;
    std::vector<float> out_norm_;
    std::vector<Layer> layers_;
    int pos_ = 0;

    // The weights of t, checked to be q8_0 with `rows` rows of `cols` values (GGUF lists dims as [cols, rows]).
    static const BlockQ8_0* q8(const TensorInfo& t, int cols, int rows) {
        if (t.type != GGML_Q8_0) throw std::runtime_error(t.name + " is not q8_0");
        if (t.row_length() != (std::uint64_t)cols || t.rows() != (std::uint64_t)rows)
            throw std::runtime_error(t.name + " should be " + std::to_string(cols) + " x " + std::to_string(rows));
        return (const BlockQ8_0*)t.data;
    }
    static std::vector<float> floats(const Gguf& g, const std::string& name) {
        const TensorInfo& t = g.need_tensor(name);
        std::vector<float> out(t.elements());
        dequantize_row(t, 0, out.data());
        return out;
    }
    void attention_head(float* out, const float* qh, const float* kc, const float* vc, int n_tokens, int hh) {
        int kvh = hh / (c.n_head / c.n_kv_head);
        int hd = c.head_dim, kvd = c.kv_dim();
        float scale = 1.0f / std::sqrt((float)hd);
        std::vector<float> s(n_tokens);
        for (int t = 0; t < n_tokens; ++t) {
            const float* kt = kc + (std::size_t)t * kvd + kvh * hd;
            float acc = 0;
            for (int d = 0; d < hd; ++d) acc += qh[d] * kt[d];
            s[t] = acc * scale;
        }
        softmax(s.data(), n_tokens);
        for (int d = 0; d < hd; ++d) out[d] = 0;
        for (int t = 0; t < n_tokens; ++t) {
            const float* vt = vc + (std::size_t)t * kvd + kvh * hd;
            for (int d = 0; d < hd; ++d) out[d] += s[t] * vt[d];
        }
    }
};

// ------------------------------------------------------------------ stage 9 and 10: choosing a token

inline int argmax(const float* x, int n) {
    int best = 0;
    for (int k = 1; k < n; ++k)
        if (x[k] > x[best]) best = k;
    return best;
}

struct Candidate {
    int id;
    float logit;
    float p;
};

struct SamplerParams {
    float temp = 0.0f;
    int top_k = 0;
    float top_p = 1.0f;
    float min_p = 0.0f;
};

// llama.cpp's order: top-k, then top-p, then min-p (on probabilities of the raw logits), then temperature.
// Returns the kept candidates with their final probabilities, most likely first (ties: smaller id first).
inline std::vector<Candidate> filter_candidates(const float* logits, int n, const SamplerParams& sp) {
    std::vector<Candidate> c(n);
    for (int k = 0; k < n; ++k) c[k] = {k, logits[k], 0};
    std::sort(c.begin(), c.end(), [](const Candidate& a, const Candidate& b) {
        return a.logit != b.logit ? a.logit > b.logit : a.id < b.id;
    });
    if (sp.top_k > 0 && sp.top_k < (int)c.size()) c.resize(sp.top_k);
    auto probs = [&](float temp) {
        double sum = 0;
        for (auto& x : c) sum += std::exp((double)(x.logit - c[0].logit) / temp);
        for (auto& x : c) x.p = (float)(std::exp((double)(x.logit - c[0].logit) / temp) / sum);
    };
    if (sp.top_p < 1.0f) {
        probs(1.0f);
        double cum = 0;
        std::size_t keep = c.size();
        for (std::size_t k = 0; k < c.size(); ++k) {
            cum += c[k].p;
            if (cum >= sp.top_p) { keep = k + 1; break; }
        }
        c.resize(keep);
    }
    if (sp.min_p > 0.0f) {
        probs(1.0f);
        float limit = sp.min_p * c[0].p;
        std::size_t keep = 1;
        while (keep < c.size() && c[keep].p >= limit) ++keep;
        c.resize(keep);
    }
    probs(sp.temp > 0 ? sp.temp : 1.0f);
    return c;
}

// The candidate where the running total of probabilities first passes u (0 <= u < 1).
inline int pick(const std::vector<Candidate>& c, double u) {
    double cum = 0;
    for (const auto& x : c) {
        cum += x.p;
        if (u < cum) return x.id;
    }
    return c.back().id;
}

class Sampler {
public:
    Sampler(SamplerParams p, std::uint64_t seed) : p_(p), rng_(seed) {}
    int next(const float* logits, int n) {
        if (p_.temp <= 0) return argmax(logits, n);
        auto c = filter_candidates(logits, n, p_);
        return pick(c, std::uniform_real_distribution<double>(0.0, 1.0)(rng_));
    }

private:
    SamplerParams p_;
    std::mt19937_64 rng_;
};

}  // namespace llm
