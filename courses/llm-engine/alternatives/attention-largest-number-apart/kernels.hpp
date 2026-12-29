// Stage 5 to 8 and 14: the math of one layer, threads and SIMD, attention, many tokens at once.
#pragma once
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <functional>
#include <thread>
#include <vector>

#if defined(__x86_64__) || defined(_M_X64)
#include <immintrin.h>
#endif

#include "gguf.hpp"

namespace llm {

// ------------------------------------------------------------------ stage 5: small pieces

inline float silu(float x) { return x / (1.0f + std::exp(-x)); }

inline void rmsnorm(float* out, const float* x, const float* weight, int n, float eps) {
    double ss = 0;
    for (int k = 0; k < n; ++k) ss += (double)x[k] * x[k];
    float scale = (float)(1.0 / std::sqrt(ss / n + eps));
    for (int k = 0; k < n; ++k) out[k] = x[k] * scale * weight[k];
}

inline void softmax(float* x, int n) {
    float mx = x[0];
    for (int k = 1; k < n; ++k) mx = x[k] > mx ? x[k] : mx;
    double sum = 0;
    for (int k = 0; k < n; ++k) {
        x[k] = std::exp(x[k] - mx);
        sum += x[k];
    }
    float inv = (float)(1.0 / sum);
    for (int k = 0; k < n; ++k) x[k] *= inv;
}

// Rotary position embedding, the "NeoX" layout Qwen uses: element k is paired with element k + head_dim/2.
inline void rope(float* x, int head_dim, int pos, float theta) {
    // The frequencies depend only on head_dim and theta: work them out once, not for every head of every token.
    thread_local int cached_dim = 0;
    thread_local float cached_theta = 0;
    thread_local std::vector<double> freq;
    if (cached_dim != head_dim || cached_theta != theta) {
        freq.resize(head_dim / 2);
        for (int k = 0; k < head_dim / 2; ++k) freq[k] = std::pow((double)theta, -2.0 * k / head_dim);
        cached_dim = head_dim;
        cached_theta = theta;
    }
    int half = head_dim / 2;
    for (int k = 0; k < half; ++k) {
        double angle = pos * freq[k];
        float c = (float)std::cos(angle), s = (float)std::sin(angle);
        float a = x[k], b = x[k + half];
        x[k] = a * c - b * s;
        x[k + half] = a * s + b * c;
    }
}

// ------------------------------------------------------------------ stage 6: a pool of threads

class ThreadPool {
public:
    static ThreadPool& get() {
        static ThreadPool pool;
        return pool;
    }
    void set_threads(int n) {
        stop_workers();
        n_ = n < 1 ? 1 : n;
        stop_ = false;
        // Each worker starts from the current generation, so a job posted before it gets going is not missed.
        std::uint64_t now = generation_.load(std::memory_order_acquire);
        for (int k = 1; k < n_; ++k) workers_.emplace_back([this, k, now] { work(k, now); });
    }
    int threads() const { return n_; }
    // Runs fn(begin, end) over [0, n) split into one chunk per thread; returns when all are done.
    void parallel_for(int n, const std::function<void(int, int)>& fn) {
        if (n_ == 1 || n < 2) { fn(0, n); return; }
        job_ = &fn;
        job_n_ = n;
        done_.store(0, std::memory_order_relaxed);
        generation_.fetch_add(1, std::memory_order_seq_cst);
        if (sleepers_.load(std::memory_order_seq_cst) > 0) generation_.notify_all();
        run_chunk(0);
        while (done_.load(std::memory_order_acquire) != n_ - 1) spin_pause();
    }
    ~ThreadPool() { stop_workers(); }

private:
    ThreadPool() { set_threads(1); }
    int n_ = 1;
    std::vector<std::thread> workers_;
    std::atomic<std::uint64_t> generation_{0};
    std::atomic<int> done_{0};
    std::atomic<bool> stop_{false};
    std::atomic<int> sleepers_{0};  // workers blocked in generation_.wait(), so parallel_for knows to wake them
    const std::function<void(int, int)>* job_ = nullptr;
    int job_n_ = 0;

    static void spin_pause() {
#if defined(__x86_64__) || defined(_M_X64)
        _mm_pause();  // SSE2, on every x86-64 processor: tells the core this is a wait loop
#endif
    }
    void run_chunk(int k) {
        int per = (job_n_ + n_ - 1) / n_;
        int b = k * per, e = b + per < job_n_ ? b + per : job_n_;
        if (b < e) (*job_)(b, e);
    }
    void work(int k, std::uint64_t seen) {
        for (;;) {
            // Spin briefly (jobs come every few microseconds while the model runs), then sleep so an idle
            // engine, for example one waiting for the next chat message, does not keep every core busy.
            int spins = 0;
            while (generation_.load(std::memory_order_acquire) == seen) {
                if (++spins < 20000) { spin_pause(); continue; }
                sleepers_.fetch_add(1, std::memory_order_seq_cst);
                generation_.wait(seen, std::memory_order_acquire);
                sleepers_.fetch_sub(1, std::memory_order_relaxed);
            }
            if (stop_.load(std::memory_order_acquire)) return;
            seen = generation_.load(std::memory_order_acquire);
            run_chunk(k);
            done_.fetch_add(1, std::memory_order_release);
        }
    }
    void stop_workers() {
        stop_.store(true, std::memory_order_release);
        generation_.fetch_add(1, std::memory_order_seq_cst);  // wakes spinning and sleeping workers alike
        generation_.notify_all();
        for (auto& w : workers_) w.join();
        workers_.clear();
    }
};

// How many threads matvec and the model use (1 by default).
inline void set_threads(int n) { ThreadPool::get().set_threads(n); }

// ------------------------------------------------------------------ stage 7: int8 activations

// An input vector cut into blocks of 32 and stored like the weights: a scale and 32 signed bytes.
struct BlockQ8x {
    float d;
    std::int8_t qs[32];
};

inline void quantize_row(const float* x, BlockQ8x* out, int n) {
    for (int b = 0; b < n / 32; ++b) {
        const float* v = x + b * 32;
        float amax = 0;
        for (int k = 0; k < 32; ++k) amax = std::fabs(v[k]) > amax ? std::fabs(v[k]) : amax;
        float d = amax / 127.0f;
        float id = d != 0 ? 1.0f / d : 0.0f;
        out[b].d = d;
        for (int k = 0; k < 32; ++k) out[b].qs[k] = (std::int8_t)std::lround(v[k] * id);
    }
}

// Dot product of one weight row with one quantized input, both n long.
inline float dot_q8(const BlockQ8_0* w, const BlockQ8x* x, int n) {
    int nb = n / 32;
#ifdef __AVX2__
    __m256 acc = _mm256_setzero_ps();
    const __m256i ones = _mm256_set1_epi16(1);
    for (int b = 0; b < nb; ++b) {
        __m256i a = _mm256_loadu_si256((const __m256i*)w[b].qs);
        __m256i v = _mm256_loadu_si256((const __m256i*)x[b].qs);
        __m256i p16 = _mm256_maddubs_epi16(_mm256_sign_epi8(a, a), _mm256_sign_epi8(v, a));
        __m256 p = _mm256_cvtepi32_ps(_mm256_madd_epi16(p16, ones));
        acc = _mm256_fmadd_ps(_mm256_set1_ps(half_to_float(w[b].d) * x[b].d), p, acc);
    }
    __m128 s = _mm_add_ps(_mm256_castps256_ps128(acc), _mm256_extractf128_ps(acc, 1));
    s = _mm_add_ps(s, _mm_movehl_ps(s, s));
    s = _mm_add_ss(s, _mm_movehdup_ps(s));
    return _mm_cvtss_f32(s);
#else
    float sum = 0;
    for (int b = 0; b < nb; ++b) {
        int isum = 0;
        for (int k = 0; k < 32; ++k) isum += w[b].qs[k] * x[b].qs[k];
        sum += half_to_float(w[b].d) * x[b].d * isum;
    }
    return sum;
#endif
}

// Four input vectors against one weight row at once: the row is loaded once and used four times.
inline void dot_q8_x4(const BlockQ8_0* w, const BlockQ8x* const* x, int n, float* out) {
    int nb = n / 32;
#ifdef __AVX2__
    __m256 acc[4] = {_mm256_setzero_ps(), _mm256_setzero_ps(), _mm256_setzero_ps(), _mm256_setzero_ps()};
    const __m256i ones = _mm256_set1_epi16(1);
    for (int b = 0; b < nb; ++b) {
        __m256i a = _mm256_loadu_si256((const __m256i*)w[b].qs);
        __m256i sa = _mm256_sign_epi8(a, a);
        float dw = half_to_float(w[b].d);
        for (int t = 0; t < 4; ++t) {
            __m256i v = _mm256_loadu_si256((const __m256i*)x[t][b].qs);
            __m256i p16 = _mm256_maddubs_epi16(sa, _mm256_sign_epi8(v, a));
            __m256 p = _mm256_cvtepi32_ps(_mm256_madd_epi16(p16, ones));
            acc[t] = _mm256_fmadd_ps(_mm256_set1_ps(dw * x[t][b].d), p, acc[t]);
        }
    }
    for (int t = 0; t < 4; ++t) {
        __m128 s = _mm_add_ps(_mm256_castps256_ps128(acc[t]), _mm256_extractf128_ps(acc[t], 1));
        s = _mm_add_ps(s, _mm_movehl_ps(s, s));
        s = _mm_add_ss(s, _mm_movehdup_ps(s));
        out[t] = _mm_cvtss_f32(s);
    }
#else
    for (int t = 0; t < 4; ++t) out[t] = dot_q8(w, x[t], n);
#endif
}

// ------------------------------------------------------------------ stage 5: matrix times vector

// out[r] = sum over c of w[r][c] * x[c]. w is `rows` rows of `cols` weights in Q8_0 blocks.
inline void matvec(float* out, const BlockQ8_0* w, const float* x, int rows, int cols) {
    std::vector<BlockQ8x> xq(cols / 32);
    quantize_row(x, xq.data(), cols);
    int nb = cols / 32;
    ThreadPool::get().parallel_for(rows, [&](int b, int e) {
        for (int r = b; r < e; ++r) out[r] = dot_q8(w + (std::size_t)r * nb, xq.data(), cols);
    });
}

// Stage 14: many input vectors at once. x is n_tok vectors of `cols`, out is n_tok vectors of `rows`.
inline void matmul(float* out, const BlockQ8_0* w, const float* x, int n_tok, int rows, int cols) {
    int nb = cols / 32;
    std::vector<BlockQ8x> xq((std::size_t)n_tok * nb);
    ThreadPool::get().parallel_for(n_tok, [&](int b, int e) {
        for (int t = b; t < e; ++t) quantize_row(x + (std::size_t)t * cols, xq.data() + (std::size_t)t * nb, cols);
    });
    // Rows are split between threads; each thread walks its rows in tiles so the weights it reads stay
    // in its cache while all the tokens pass over them.
    const int kRowTile = 16;
    int tiles = (rows + kRowTile - 1) / kRowTile;
    ThreadPool::get().parallel_for(tiles, [&](int tb, int te) {
        for (int tile = tb; tile < te; ++tile) {
            int r0 = tile * kRowTile, r1 = r0 + kRowTile < rows ? r0 + kRowTile : rows;
            int t = 0;
            for (; t + 4 <= n_tok; t += 4) {
                const BlockQ8x* xs[4];
                for (int j = 0; j < 4; ++j) xs[j] = xq.data() + (std::size_t)(t + j) * nb;
                for (int r = r0; r < r1; ++r) {
                    float o[4];
                    dot_q8_x4(w + (std::size_t)r * nb, xs, cols, o);
                    for (int j = 0; j < 4; ++j) out[(std::size_t)(t + j) * rows + r] = o[j];
                }
            }
            for (; t < n_tok; ++t)
                for (int r = r0; r < r1; ++r)
                    out[(std::size_t)t * rows + r] =
                        dot_q8(w + (std::size_t)r * nb, xq.data() + (std::size_t)t * nb, cols);
        }
    });
}

// ------------------------------------------------------------------ stage 8: attention and the key-value cache

// The nearest 16-bit float, the way half_to_float reads it back.
inline std::uint16_t float_to_half(float x) {
#ifdef __F16C__
    return (std::uint16_t)_cvtss_sh(x, _MM_FROUND_TO_NEAREST_INT);
#else
    std::uint16_t sign = std::signbit(x) ? 0x8000 : 0;
    double a = std::fabs((double)x);
    if (std::isnan(x)) return sign | 0x7E00;
    if (a >= 65520.0) return sign | 0x7C00;  // rounds up to infinity
    int e = -14;  // the exponent of the smallest normal numbers; anything below them shares it
    if (a >= std::ldexp(1.0, -14)) e = std::ilogb(a);
    int m = (int)std::lrint(std::ldexp(a, 10 - e));  // the fraction with its leading 1, in units of 2^(e-10)
    return (std::uint16_t)(sign | (((e + 14) << 10) + m));  // a carry out of the fraction raises the exponent
#endif
}

// The keys and values of one layer, one row of n_kv_head * head_dim numbers per position. A row is cut into blocks of
// 32 numbers that share one scale, like the weights, except that the largest number of a block is stored apart as a
// 16-bit float. Some keys have one number that is far larger than the rest, and it would make their steps too coarse.
class KvCache {
public:
    static constexpr int kBlock = 32;
    explicit KvCache(int n_kv_head = 0, int head_dim = 0, int positions = 0)
        : head_dim_(head_dim), row_((std::size_t)n_kv_head * head_dim / kBlock) {
        k_.reserve(row_ * positions);
        v_.reserve(row_ * positions);
    }
    int size() const { return row_ ? (int)(k_.size() / row_) : 0; }
    void append(const float* k, const float* v) {
        for (std::size_t b = 0; b < row_; ++b) k_.push_back(pack(k + b * kBlock));
        for (std::size_t b = 0; b < row_; ++b) v_.push_back(pack(v + b * kBlock));
    }
    // Forget position n and everything after it.
    void truncate(int n) {
        k_.resize(row_ * n);
        v_.resize(row_ * n);
    }
    // The dot product of qh with the key of one position and key-value head.
    float dot(const float* qh, int pos, int kvh) const {
        const Block* k = &k_[row_ * pos + (std::size_t)kvh * head_dim_ / kBlock];
        float sum = 0;
        for (int b = 0; b < head_dim_ / kBlock; ++b, qh += kBlock) {
            float part = 0;
            for (int d = 0; d < kBlock; ++d) part += qh[d] * k[b].q[d];
            sum += part * half_to_float(k[b].scale) + qh[k[b].at] * half_to_float(k[b].largest);
        }
        return sum;
    }
    // out += weight * the value of one position and key-value head.
    void add(float* out, float weight, int pos, int kvh) const {
        const Block* v = &v_[row_ * pos + (std::size_t)kvh * head_dim_ / kBlock];
        for (int b = 0; b < head_dim_ / kBlock; ++b, out += kBlock) {
            float w = weight * half_to_float(v[b].scale);
            for (int d = 0; d < kBlock; ++d) out[d] += w * v[b].q[d];
            out[v[b].at] += weight * half_to_float(v[b].largest);
        }
    }
    // Stage 13: forget the positions from .. from+count-1 and move the later ones down. A stored key is rotated for
    // its old position, so rotate it back by count.
    void remove(int from, int count, float theta) {
        k_.erase(k_.begin() + row_ * from, k_.begin() + row_ * (from + count));
        v_.erase(v_.begin() + row_ * from, v_.begin() + row_ * (from + count));
        const int blocks = head_dim_ / kBlock;
        std::vector<float> key(head_dim_);
        for (std::size_t at = row_ * from; at < k_.size(); at += blocks) {
            for (int d = 0; d < head_dim_; ++d)
                key[d] = half_to_float(k_[at + d / kBlock].scale) * k_[at + d / kBlock].q[d % kBlock];
            for (int b = 0; b < blocks; ++b) key[b * kBlock + k_[at + b].at] = half_to_float(k_[at + b].largest);
            rope(key.data(), head_dim_, -count, theta);
            for (int b = 0; b < blocks; ++b) k_[at + b] = pack(&key[b * kBlock]);
        }
    }

private:
    struct Block {
        std::uint16_t scale;    // a 16-bit float, for the numbers in q
        std::uint16_t largest;  // a 16-bit float: the largest number, which has a 0 in q
        std::uint8_t at;        // where it stands
        std::int8_t q[kBlock];
    };
    static Block pack(const float* x) {
        Block b;
        int at = 0;
        for (int d = 1; d < kBlock; ++d) if (std::fabs(x[d]) > std::fabs(x[at])) at = d;
        float next = 0;  // the largest of the others
        for (int d = 0; d < kBlock; ++d) if (d != at) next = std::max(next, std::fabs(x[d]));
        b.at = (std::uint8_t)at;
        b.largest = float_to_half(x[at]);
        b.scale = float_to_half(next / 127.0f);
        const float scale = half_to_float(b.scale);
        for (int d = 0; d < kBlock; ++d) {
            const float q = scale > 0 && d != at ? std::round(x[d] / scale) : 0;
            b.q[d] = (std::int8_t)std::min(127.0f, std::max(-127.0f, q));
        }
        return b;
    }
    int head_dim_;
    std::size_t row_;  // blocks in one row
    std::vector<Block> k_, v_;
};

// The same two operations over plain arrays: n_tokens rows of n_kv_head * head_dim floats.
struct FloatRows {
    const float *k, *v;
    int n_kv_head, head_dim;
    std::size_t at(int pos, int kvh) const { return ((std::size_t)pos * n_kv_head + kvh) * head_dim; }
    float dot(const float* qh, int pos, int kvh) const {
        const float* key = k + at(pos, kvh);
        float sum = 0;
        for (int d = 0; d < head_dim; ++d) sum += qh[d] * key[d];
        return sum;
    }
    void add(float* out, float weight, int pos, int kvh) const {
        const float* value = v + at(pos, kvh);
        for (int d = 0; d < head_dim; ++d) out[d] += weight * value[d];
    }
};

// One query head looks at positions 0 .. n_tokens-1 of key-value head kvh. Rows is a KvCache or FloatRows.
template <class Rows>
void attention_head(float* out, const float* qh, const Rows& rows, int n_tokens, int kvh, int head_dim) {
    float scale = 1.0f / std::sqrt((float)head_dim);
    std::vector<float> scores(n_tokens);
    for (int t = 0; t < n_tokens; ++t) scores[t] = rows.dot(qh, t, kvh) * scale;
    softmax(scores.data(), n_tokens);
    for (int d = 0; d < head_dim; ++d) out[d] = 0;
    for (int t = 0; t < n_tokens; ++t) rows.add(out, scores[t], t, kvh);
}

// One position attends to all positions 0 .. n_tokens-1 (itself included).
// q and out: n_head * head_dim. Query head h uses key-value head h / (n_head / n_kv_head).
template <class Rows>
void attention(float* out, const float* q, const Rows& rows, int n_tokens, int n_head, int n_kv_head, int head_dim) {
    int group = n_head / n_kv_head;
    for (int h = 0; h < n_head; ++h) {
        int kvh = h / group;
        attention_head(out + h * head_dim, q + h * head_dim, rows, n_tokens, kvh, head_dim);
    }
}
inline void attention(float* out, const float* q, const float* k_cache, const float* v_cache, int n_tokens,
                      int n_head, int n_kv_head, int head_dim) {
    attention(out, q, FloatRows{k_cache, v_cache, n_kv_head, head_dim}, n_tokens, n_head, n_kv_head, head_dim);
}

}  // namespace llm
