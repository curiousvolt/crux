"""Other designs for the decision stages, as text that make_broken.py puts in place of the one in reference/."""
from pathlib import Path

REF = Path(__file__).resolve().parent.parent / "reference"


def between(file, start, end):
    """The part of a reference file from `start` up to `end`."""
    text = (REF / file).read_text(encoding="utf-8")
    return text[text.index(start):text.index(end)]


# ------------------------------------------------------------------ stage 8: how the cache stores its numbers

CACHE_F16 = between("kernels.hpp", "// The keys and values of one layer, one row of", "// The same two operations over plain")

CACHE_F32 = r"""// The keys and values of one layer, one row of n_kv_head * head_dim numbers per position, as 32-bit floats.
class KvCache {
public:
    explicit KvCache(int n_kv_head = 0, int head_dim = 0, int positions = 0)
        : head_dim_(head_dim), row_((std::size_t)n_kv_head * head_dim) {
        k_.reserve(row_ * positions);
        v_.reserve(row_ * positions);
    }
    int size() const { return row_ ? (int)(k_.size() / row_) : 0; }
    void append(const float* k, const float* v) {
        for (std::size_t j = 0; j < row_; ++j) k_.push_back(k[j]);
        for (std::size_t j = 0; j < row_; ++j) v_.push_back(v[j]);
    }
    // Forget position n and everything after it.
    void truncate(int n) {
        k_.resize(row_ * n);
        v_.resize(row_ * n);
    }
    // The dot product of qh with the key of one position and key-value head.
    float dot(const float* qh, int pos, int kvh) const {
        const float* k = &k_[row_ * pos + (std::size_t)kvh * head_dim_];
        float sum = 0;
        int d = 0;
#if defined(__AVX2__) && defined(__F16C__)
        __m256 acc = _mm256_setzero_ps();
        for (; d + 8 <= head_dim_; d += 8)
            acc = _mm256_fmadd_ps(_mm256_loadu_ps(qh + d), _mm256_loadu_ps(k + d), acc);
        float part[8];
        _mm256_storeu_ps(part, acc);
        for (float p : part) sum += p;
#endif
        for (; d < head_dim_; ++d) sum += qh[d] * k[d];
        return sum;
    }
    // out += weight * the value of one position and key-value head.
    void add(float* out, float weight, int pos, int kvh) const {
        const float* v = &v_[row_ * pos + (std::size_t)kvh * head_dim_];
        int d = 0;
#if defined(__AVX2__) && defined(__F16C__)
        for (; d + 8 <= head_dim_; d += 8)
            _mm256_storeu_ps(out + d, _mm256_fmadd_ps(_mm256_set1_ps(weight),
                                                      _mm256_loadu_ps(v + d),
                                                      _mm256_loadu_ps(out + d)));
#endif
        for (; d < head_dim_; ++d) out[d] += weight * v[d];
    }
    // Stage 13: forget the positions from .. from+count-1 and move the later ones down. A stored key is rotated for
    // its old position, so rotate it back by count.
    void remove(int from, int count, float theta) {
        k_.erase(k_.begin() + row_ * from, k_.begin() + row_ * (from + count));
        v_.erase(v_.begin() + row_ * from, v_.begin() + row_ * (from + count));
        std::vector<float> key(head_dim_);
        for (std::size_t at = row_ * from; at < k_.size(); at += head_dim_) {
            for (int d = 0; d < head_dim_; ++d) key[d] = k_[at + d];
            rope(key.data(), head_dim_, -count, theta);
            for (int d = 0; d < head_dim_; ++d) k_[at + d] = key[d];
        }
    }

private:
    int head_dim_;
    std::size_t row_;
    std::vector<float> k_, v_;
};

"""

CACHE_Q8 = r"""// The keys and values of one layer, one row of n_kv_head * head_dim numbers per position. A row is cut into blocks of
// 32 numbers that share one scale, like the weights.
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
            sum += part * half_to_float(k[b].scale);
        }
        return sum;
    }
    // out += weight * the value of one position and key-value head.
    void add(float* out, float weight, int pos, int kvh) const {
        const Block* v = &v_[row_ * pos + (std::size_t)kvh * head_dim_ / kBlock];
        for (int b = 0; b < head_dim_ / kBlock; ++b, out += kBlock) {
            float w = weight * half_to_float(v[b].scale);
            for (int d = 0; d < kBlock; ++d) out[d] += w * v[b].q[d];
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
            rope(key.data(), head_dim_, -count, theta);
            for (int b = 0; b < blocks; ++b) k_[at + b] = pack(&key[b * kBlock]);
        }
    }

private:
    struct Block {
        std::uint16_t scale;  // a 16-bit float
        std::int8_t q[kBlock];
    };
    static Block pack(const float* x) {
        float largest = 0;
        for (int d = 0; d < kBlock; ++d) largest = std::max(largest, std::fabs(x[d]));
        Block b;
        b.scale = float_to_half(largest / 127.0f);
        const float scale = half_to_float(b.scale);
        for (int d = 0; d < kBlock; ++d) {
            float q = scale > 0 ? std::round(x[d] / scale) : 0;
            b.q[d] = (std::int8_t)std::min(127.0f, std::max(-127.0f, q));
        }
        return b;
    }
    int head_dim_;
    std::size_t row_;  // blocks in one row
    std::vector<Block> k_, v_;
};

"""

CACHE_Q4 = r"""// The keys and values of one layer, one row of n_kv_head * head_dim numbers per position. A row is cut into blocks of
// 32 numbers that share one scale, with 4 bits for each number.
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
            for (int d = 0; d < kBlock; ++d) part += qh[d] * k[b].at(d);
            sum += part * half_to_float(k[b].scale);
        }
        return sum;
    }
    // out += weight * the value of one position and key-value head.
    void add(float* out, float weight, int pos, int kvh) const {
        const Block* v = &v_[row_ * pos + (std::size_t)kvh * head_dim_ / kBlock];
        for (int b = 0; b < head_dim_ / kBlock; ++b, out += kBlock) {
            float w = weight * half_to_float(v[b].scale);
            for (int d = 0; d < kBlock; ++d) out[d] += w * v[b].at(d);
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
                key[d] = half_to_float(k_[at + d / kBlock].scale) * k_[at + d / kBlock].at(d % kBlock);
            rope(key.data(), head_dim_, -count, theta);
            for (int b = 0; b < blocks; ++b) k_[at + b] = pack(&key[b * kBlock]);
        }
    }

private:
    struct Block {
        std::uint16_t scale;  // a 16-bit float
        std::uint8_t two[kBlock / 2];  // two numbers of -7 to 7 in each byte
        int at(int d) const { return (two[d / 2] >> (d % 2 * 4) & 15) - 8; }
    };
    static Block pack(const float* x) {
        float largest = 0;
        for (int d = 0; d < kBlock; ++d) largest = std::max(largest, std::fabs(x[d]));
        Block b = {};
        b.scale = float_to_half(largest / 7.0f);
        const float scale = half_to_float(b.scale);
        for (int d = 0; d < kBlock; ++d) {
            float q = scale > 0 ? std::round(x[d] / scale) : 0;
            b.two[d / 2] |= (std::uint8_t)(((int)std::min(7.0f, std::max(-7.0f, q)) + 8) << (d % 2 * 4));
        }
        return b;
    }
    int head_dim_;
    std::size_t row_;  // blocks in one row
    std::vector<Block> k_, v_;
};

"""


# ------------------------------------------------------------------ stage 11: when to guess, and how many tokens

DRAFTER = between("generate.hpp", "// Looks for the last", "// ------------------------------------------------------------------ stage 13")

# Guesses twice as many tokens as the match is long, from a match of 4 on.
DRAFTER_BY_LENGTH = r"""// Looks for the last tokens earlier in the text. The longer the match, the longer the guess.
class Drafter {
public:
    std::vector<int> guess(const std::vector<int>& text) {
        const int n = (int)text.size();
        for (int end = n - 1; end >= kShortest; --end) {  // the latest place first
            int match = 0;
            while (match < end && match < kMaxGuess && text[end - 1 - match] == text[n - 1 - match]) ++match;
            if (match < kShortest) continue;
            auto from = text.begin() + end;
            return {from, from + std::min({2 * match, kMaxGuess, n - end})};
        }
        return {};
    }
    // Told after each pass: of `guessed` tokens, the first `right` were right. This design does not need it.
    void result(int guessed, int right) { (void)guessed, (void)right; }

private:
    static constexpr int kShortest = 4;
};

"""
