// Stage 5 to 8 and 14: the math of one layer, threads and SIMD, attention, many tokens at once.
#pragma once
#include <atomic>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <functional>
#include <thread>
#include <vector>

#ifdef __AVX2__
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
    float fsum = 0;
    for (int b = 0; b < nb; ++b)
        for (int k = 0; k < 32; ++k)
            fsum += (half_to_float(w[b].d) * w[b].qs[k]) * (x[b].d * x[b].qs[k]);
    return fsum;
#if 0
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

// ------------------------------------------------------------------ stage 8: attention

// One position attends to all positions 0 .. n_tokens-1 (itself included).
// q: n_head * head_dim. k_cache and v_cache: n_tokens rows of n_kv_head * head_dim.
// Query head h uses key/value head h / (n_head / n_kv_head). out: n_head * head_dim.
inline void attention(float* out, const float* q, const float* k_cache, const float* v_cache, int n_tokens,
                      int n_head, int n_kv_head, int head_dim) {
    int group = n_head / n_kv_head;
    int kv_dim = n_kv_head * head_dim;
    float scale = 1.0f / std::sqrt((float)head_dim);
    std::vector<float> scores(n_tokens);
    for (int h = 0; h < n_head; ++h) {
        const float* qh = q + h * head_dim;
        int kvh = h / group;
        for (int t = 0; t < n_tokens; ++t) {
            const float* kt = k_cache + (std::size_t)t * kv_dim + kvh * head_dim;
            float s = 0;
            for (int d = 0; d < head_dim; ++d) s += qh[d] * kt[d];
            scores[t] = s * scale;
        }
        softmax(scores.data(), n_tokens);
        float* oh = out + h * head_dim;
        for (int d = 0; d < head_dim; ++d) oh[d] = 0;
        for (int t = 0; t < n_tokens; ++t) {
            const float* vt = v_cache + (std::size_t)t * kv_dim + kvh * head_dim;
            float p = scores[t];
            for (int d = 0; d < head_dim; ++d) oh[d] += p * vt[d];
        }
    }
}

}  // namespace llm
