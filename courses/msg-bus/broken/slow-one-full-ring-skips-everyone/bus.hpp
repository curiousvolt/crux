#pragma once
// Base solution written by the test author from the contract only.
#include <atomic>
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <memory>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>
#include <unordered_map>
#include <vector>

namespace bus {

// ---------------------------------------------------------------- stage 1, 2, 3: Ring
// Same layout as the reference (rigtorp::SPSCQueue), so later stages are not held back by Ring speed.
inline constexpr std::size_t kRingBlock = 128;
template <class T, std::size_t N>
class Ring {
    static_assert(N >= 2 && N <= (std::size_t(1) << 20) && (N & (N - 1)) == 0,
                  "Ring size must be a power of two from 2 to 2^20");

public:
    static constexpr std::size_t capacity() { return N; }

    bool try_push(const T& value) {
        const std::size_t tail = w_.tail;  // own index: the private copy, no atomic load
        if (tail - w_.cached_head == N) {
            w_.cached_head = head_.load(std::memory_order_acquire);
            if (tail - w_.cached_head == N) return false;
        }
        w_.slots[kPad + (tail & kMask)] = value;
        w_.tail = tail + 1;
        tail_.store(tail + 1, std::memory_order_release);  // publishes the slot write
        return true;
    }

    std::optional<T> try_pop() {
        const std::size_t head = r_.head;
        if (head == r_.cached_tail) {
            r_.cached_tail = tail_.load(std::memory_order_acquire);
            if (head == r_.cached_tail) return std::nullopt;
        }
        std::optional<T> value{std::move(r_.slots[kPad + (head & kMask)])};
        r_.head = head + 1;
        head_.store(head + 1, std::memory_order_release);  // hands the slot back
        return value;
    }

    // Approximate while both threads run, but on the safe side for the thread that calls it.
    std::size_t size() const {
        const std::size_t head = head_.load(std::memory_order_acquire);
        const std::size_t tail = tail_.load(std::memory_order_acquire);
        return tail - head < N ? tail - head : N;
    }

private:
    static constexpr std::size_t kMask = N - 1;
    // Padding slots at both ends keep the slot array off cache lines that belong to other heap objects.
    static constexpr std::size_t kPad = (kRingBlock - 1) / sizeof(T) + 1;

    // The slots live on the heap so a Ring of 2^20 items is safe on the stack.
    const std::unique_ptr<T[]> storage_ = std::make_unique<T[]>(N + 2 * kPad);

    // Four blocks of kRingBlock bytes, the layout of rigtorp::SPSCQueue:
    //   head_  the consumer's published index, alone, because the producer reads it;
    //   r_     the consumer's private state, touched by the consumer only;
    //   tail_  the producer's published index, alone, because the consumer spins on it;
    //   w_     the producer's private state.
    // If a private field shared a line with a published index, the other thread's reads would pull
    // that line away on every call and the owner would pay a cache miss to get it back.
    alignas(kRingBlock) std::atomic<std::size_t> head_{0};
    struct alignas(kRingBlock) Reader {
        std::size_t head;         // private copy of head_
        std::size_t cached_tail;  // last value read from tail_
        T* slots;
    } r_{0, 0, storage_.get()};
    alignas(kRingBlock) std::atomic<std::size_t> tail_{0};
    struct alignas(kRingBlock) Writer {
        std::size_t tail;         // private copy of tail_
        std::size_t cached_head;  // last value read from head_
        T* slots;
    } w_{0, 0, storage_.get()};
};

// ---------------------------------------------------------------- stage 4: Histogram
inline std::uint64_t now_ns() {
    return static_cast<std::uint64_t>(
        std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now().time_since_epoch())
            .count());
}

class Histogram {
    static constexpr int kExactBits = 20;   // values below 2^20 are exact
    static constexpr int kSubBits = 7;      // 128 buckets per power of two: error below 0.8 percent
public:
    Histogram() : exact_(std::size_t(1) << kExactBits, 0), coarse_((64 - kExactBits) << kSubBits, 0) {}
    void record(std::uint64_t ns) {
        if (count_ == 0 || ns < min_) min_ = ns;
        if (ns > max_) max_ = ns;
        ++count_;
        if (ns < (std::uint64_t(1) << kExactBits)) {
            ++exact_[ns];
        } else {
            int e = 63 - __builtin_clzll(ns);
            std::uint64_t sub = (ns >> (e - kSubBits)) & ((1u << kSubBits) - 1);
            ++coarse_[((e - kExactBits) << kSubBits) + sub];
        }
    }
    std::uint64_t count() const { return count_; }
    std::uint64_t min() const { return count_ ? min_ : 0; }
    std::uint64_t max() const { return count_ ? max_ : 0; }
    std::uint64_t percentile(double p) const {
        if (count_ == 0) return 0;
        if (p < 0) p = 0;
        if (p > 100) p = 100;
        double x = p * static_cast<double>(count_) / 100.0;
        std::uint64_t rank = static_cast<std::uint64_t>(x);
        if (static_cast<double>(rank) < x - 1e-9) ++rank;  // ceil with a little tolerance
        if (rank < 1) rank = 1;
        if (rank > count_) rank = count_;
        std::uint64_t seen = 0;
        for (std::size_t v = 0; v < exact_.size(); ++v) {
            seen += exact_[v];
            if (seen >= rank) return clamp(v);
        }
        for (std::size_t i = 0; i < coarse_.size(); ++i) {
            seen += coarse_[i];
            if (seen >= rank) {
                std::uint64_t e = (i >> kSubBits) + kExactBits;
                std::uint64_t sub = i & ((1u << kSubBits) - 1);
                return clamp(((std::uint64_t(1) << kSubBits) + sub) << (e - kSubBits));
            }
        }
        return max_;
    }

private:
    std::uint64_t clamp(std::uint64_t v) const { return v < min_ ? min_ : v > max_ ? max_ : v; }
    std::vector<std::uint64_t> exact_;
    std::vector<std::uint64_t> coarse_;
    std::uint64_t count_ = 0, min_ = 0, max_ = 0;
};

// ---------------------------------------------------------------- stage 5: MpscQueue
template <class T, std::size_t N>
class MpscQueue {
    static_assert(N >= 2 && N <= (std::size_t(1) << 20) && (N & (N - 1)) == 0,
                  "MpscQueue size must be a power of two from 2 to 2^20");
    struct Cell {
        std::atomic<std::size_t> seq;
        T data;
    };

public:
    MpscQueue() : cells_(new Cell[N]) {
        for (std::size_t i = 0; i < N; ++i) cells_[i].seq.store(i, std::memory_order_relaxed);
    }
    bool try_push(const T& v) {
        std::size_t pos = enq_.load(std::memory_order_relaxed);
        for (;;) {
            Cell& c = cells_[pos & (N - 1)];
            std::size_t seq = c.seq.load(std::memory_order_acquire);
            std::intptr_t diff = static_cast<std::intptr_t>(seq) - static_cast<std::intptr_t>(pos);
            if (diff == 0) {
                if (enq_.compare_exchange_weak(pos, pos + 1, std::memory_order_relaxed)) {
                    c.data = v;
                    c.seq.store(pos + 1, std::memory_order_release);
                    return true;
                }
            } else if (diff < 0) {
                return false;
            } else {
                pos = enq_.load(std::memory_order_relaxed);
            }
        }
    }
    std::optional<T> try_pop() {
        std::size_t pos = deq_.load(std::memory_order_relaxed);
        Cell& c = cells_[pos & (N - 1)];
        std::size_t seq = c.seq.load(std::memory_order_acquire);
        if (static_cast<std::intptr_t>(seq) - static_cast<std::intptr_t>(pos + 1) < 0) return std::nullopt;
        T v = c.data;
        c.seq.store(pos + N, std::memory_order_release);
        deq_.store(pos + 1, std::memory_order_relaxed);
        return v;
    }
    std::size_t size() const {
        std::size_t d = deq_.load(std::memory_order_relaxed);
        std::size_t e = enq_.load(std::memory_order_relaxed);
        return e >= d ? e - d : 0;
    }
    static constexpr std::size_t capacity() { return N; }

private:
    std::unique_ptr<Cell[]> cells_;
    alignas(64) std::atomic<std::size_t> enq_{0};
    alignas(64) std::atomic<std::size_t> deq_{0};
};

// ---------------------------------------------------------------- stage 6: Broadcast
template <class T, std::size_t N>
class Broadcast {
    static_assert(N >= 2 && (N & (N - 1)) == 0, "Broadcast size must be a power of two");
    static constexpr int kMaxSubs = 16;
    struct alignas(64) Pos {
        std::atomic<std::size_t> v{0};
    };

public:
    class Cursor {
    public:
        std::optional<T> try_next() {
            const std::size_t h = b_->head_.load(std::memory_order_acquire);
            if (pos_ == h) return std::nullopt;
            T v = b_->slots_[pos_ & (N - 1)];
            ++pos_;
            b_->cursors_[idx_].v.store(pos_, std::memory_order_release);
            return v;
        }

    private:
        friend class Broadcast;
        Cursor(Broadcast* b, int idx) : b_(b), idx_(idx) {}
        Broadcast* b_;
        int idx_;
        std::size_t pos_ = 0;
    };

    Cursor subscribe() {
        int idx = nsubs_.fetch_add(1, std::memory_order_acq_rel);
        if (idx >= kMaxSubs) {
            nsubs_.fetch_sub(1);
            throw std::length_error("too many subscribers");
        }
        cursors_[idx].v.store(0, std::memory_order_release);
        return Cursor(this, idx);
    }
    bool try_publish(const T& v) {
        const std::size_t h = head_.load(std::memory_order_relaxed);
        if (h - slowest_ >= N) {
            slowest_ = slowest(h);
            if (h - slowest_ >= N) return false;
        }
        slots_[h & (N - 1)] = v;
        head_.store(h + 1, std::memory_order_release);
        return true;
    }

private:
    std::size_t slowest(std::size_t h) const {
        int n = nsubs_.load(std::memory_order_acquire);
        std::size_t m = h;
        for (int i = 0; i < n; ++i) {
            std::size_t p = cursors_[i].v.load(std::memory_order_acquire);
            if (p < m) m = p;
        }
        return m;
    }
    alignas(64) std::atomic<std::size_t> head_{0};
    std::size_t slowest_ = 0;
    std::atomic<int> nsubs_{0};
    Pos cursors_[kMaxSubs];
    alignas(64) T slots_[N];
};

// ---------------------------------------------------------------- stage 7, 8: Bus
namespace detail {

class ByteRing {
public:
    explicit ByteRing(std::size_t bytes) {
        cap_ = 16;
        while (cap_ < bytes) cap_ <<= 1;
        buf_.assign(cap_, 0);
    }
    // Writer thread only. false when it does not fit.
    bool write(std::string_view payload) {
        const std::size_t need = 4 + ((payload.size() + 3) & ~std::size_t(3));
        const std::size_t h = head_.load(std::memory_order_relaxed);
        const std::size_t t = tail_.load(std::memory_order_acquire);
        const std::size_t off = h & (cap_ - 1);
        std::size_t pad = 0;
        if (off + need > cap_) pad = cap_ - off;
        if (cap_ - (h - t) < pad + need) return false;
        std::size_t at = off;
        if (pad) {
            put32(off, 0xFFFFFFFFu);
            at = 0;
        }
        put32(at, static_cast<std::uint32_t>(payload.size()));
        if (!payload.empty()) std::memcpy(&buf_[at + 4], payload.data(), payload.size());
        head_.store(h + pad + need, std::memory_order_release);
        return true;
    }
    bool fits(std::size_t n) const {
        const std::size_t need = 4 + ((n + 3) & ~std::size_t(3));
        const std::size_t h = head_.load(std::memory_order_relaxed);
        const std::size_t t = tail_.load(std::memory_order_acquire);
        const std::size_t off = h & (cap_ - 1);
        std::size_t pad = off + need > cap_ ? cap_ - off : 0;
        return cap_ - (h - t) >= pad + need;
    }
    bool read(std::string& out) {
        std::size_t t = tail_.load(std::memory_order_relaxed);
        const std::size_t h = head_.load(std::memory_order_acquire);
        if (t == h) return false;
        std::size_t off = t & (cap_ - 1);
        std::uint32_t len = get32(off);
        if (len == 0xFFFFFFFFu) {
            t += cap_ - off;
            off = 0;
            len = get32(0);
        }
        out.assign(reinterpret_cast<const char*>(&buf_[off + 4]), len);
        tail_.store(t + 4 + ((len + 3) & ~std::size_t(3)), std::memory_order_release);
        return true;
    }
    std::atomic<std::uint64_t> dropped{0};

private:
    void put32(std::size_t at, std::uint32_t v) { std::memcpy(&buf_[at], &v, 4); }
    std::uint32_t get32(std::size_t at) const {
        std::uint32_t v;
        std::memcpy(&v, &buf_[at], 4);
        return v;
    }
    std::size_t cap_;
    std::vector<unsigned char> buf_;
    alignas(64) std::atomic<std::size_t> head_{0};
    alignas(64) std::atomic<std::size_t> tail_{0};
};

inline bool valid_topic(std::string_view t) {
    if (t.empty() || t.size() > 64) return false;
    for (unsigned char c : t) {
        bool ok = (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_' ||
                  c == '.' || c == '-';
        if (!ok) return false;
    }
    return true;
}

}  // namespace detail

class Subscriber {
public:
    Subscriber() = default;
    bool try_receive(std::string& out) { return ring_->read(out); }
    std::uint64_t dropped() const { return ring_->dropped.load(std::memory_order_relaxed); }

private:
    friend class Bus;
    explicit Subscriber(std::shared_ptr<detail::ByteRing> r) : ring_(std::move(r)) {}
    std::shared_ptr<detail::ByteRing> ring_;
};

class Bus {
public:
    explicit Bus(std::size_t bytes) : bytes_(bytes) {}
    Subscriber subscribe(std::string_view topic) {
        auto ring = std::make_shared<detail::ByteRing>(bytes_);
        topics_[std::string(topic)].push_back(ring);
        return Subscriber(ring);
    }
    std::size_t publish(std::string_view topic, std::string_view payload) {
        if (!detail::valid_topic(topic) || payload.size() > 65536) return 0;
        auto it = topics_.find(std::string(topic));
        if (it == topics_.end()) return 0;
        std::size_t reached = 0;
        for (auto& ring : it->second) {
            if (!ring->fits(payload.size())) {
                for (auto& r2 : it->second) if (r2 != ring) r2->dropped.fetch_add(1, std::memory_order_relaxed);
                ring->dropped.fetch_add(1, std::memory_order_relaxed);
                return 0;
            }
        }
        for (auto& ring : it->second) {
            if (ring->write(payload)) ++reached;
            else ring->dropped.fetch_add(1, std::memory_order_relaxed);
        }
        return reached;
    }

private:
    std::size_t bytes_;
    std::unordered_map<std::string, std::vector<std::shared_ptr<detail::ByteRing>>> topics_;
};

}  // namespace bus
