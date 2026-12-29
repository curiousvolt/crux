// A small message bus: lock-free queues between threads, a latency histogram,
// and a topic bus that gives every subscriber its own byte ring.
#pragma once
#include <algorithm>
#include <array>
#include <atomic>
#include <bit>
#include <chrono>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <memory>
#include <mutex>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>
#include <unordered_map>
#include <vector>

namespace bus {

// Fields written by different threads live on different cache lines, so one
// core's writes do not keep invalidating the line the other core is reading.
inline constexpr std::size_t kCacheLine = 64;
// x86 cores fetch cache lines in adjacent pairs, so data written by different threads is kept 128 bytes apart.
inline constexpr std::size_t kFalseSharing = 128;

template <std::size_t N>
inline constexpr bool valid_capacity = N >= 2 && N <= (std::size_t{1} << 20) && std::has_single_bit(N);

// ---------------------------------------------------------------------------
// Stages 1-3: Ring, a bounded FIFO for one producer thread and one consumer thread.
//
// head_ and tail_ count items ever popped / pushed and are never wrapped; the
// slot is `index & kMask`. Each side keeps a cached copy of the other side's
// counter and only reloads it (an expensive cross-core read) when the cache
// says the ring looks full or empty.
// ---------------------------------------------------------------------------
template <class T, std::size_t N>
class Ring {
    static_assert(valid_capacity<N>, "N must be a power of two between 2 and 2^20");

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
        return std::min(tail - head, N);
    }

private:
    static constexpr std::size_t kMask = N - 1;
    // Padding slots at both ends keep the slot array off cache lines that belong to other heap objects.
    static constexpr std::size_t kPad = (kFalseSharing - 1) / sizeof(T) + 1;

    // The slots live on the heap so a Ring of 2^20 items is safe on the stack.
    const std::unique_ptr<T[]> storage_ = std::make_unique<T[]>(N + 2 * kPad);

    // Four blocks of kFalseSharing bytes, the layout of rigtorp::SPSCQueue:
    //   head_  the consumer's published index, alone, because the producer reads it;
    //   r_     the consumer's private state, touched by the consumer only;
    //   tail_  the producer's published index, alone, because the consumer spins on it;
    //   w_     the producer's private state.
    // If a private field shared a line with a published index, the other thread's reads would pull
    // that line away on every call and the owner would pay a cache miss to get it back.
    alignas(kFalseSharing) std::atomic<std::size_t> head_{0};
    struct alignas(kFalseSharing) Reader {
        std::size_t head;         // private copy of head_
        std::size_t cached_tail;  // last value read from tail_
        T* slots;
    } r_{0, 0, storage_.get()};
    alignas(kFalseSharing) std::atomic<std::size_t> tail_{0};
    struct alignas(kFalseSharing) Writer {
        std::size_t tail;         // private copy of tail_
        std::size_t cached_head;  // last value read from head_
        T* slots;
    } w_{0, 0, storage_.get()};
};

// ---------------------------------------------------------------------------
// Stage 4: latency histogram, log-linear like HdrHistogram.
//
// Values below 32 get a bucket each. Above that every power of two is cut into
// 32 equal buckets, so a bucket is at most 1/32 of its values wide. The answer
// is the middle of a bucket, which is then at most 1/64 (1.6 percent) away.
// Values from 2^41 up share the last bucket. The table never grows.
// ---------------------------------------------------------------------------
inline std::uint64_t now_ns() {
    using namespace std::chrono;
    return static_cast<std::uint64_t>(duration_cast<nanoseconds>(steady_clock::now().time_since_epoch()).count());
}

class Histogram {
public:
    void record(std::uint64_t ns) {
        ++counts_[bucket_of(ns)];
        ++count_;
        min_ = std::min(min_, ns);
        max_ = std::max(max_, ns);
    }

    std::uint64_t count() const { return count_; }
    std::uint64_t min() const { return count_ ? min_ : 0; }
    std::uint64_t max() const { return max_; }

    // Smallest recorded value v such that at least p percent of the values are <= v.
    std::uint64_t percentile(double p) const {
        if (count_ == 0) return 0;
        p = std::clamp(p, 0.0, 100.0);
        // The factor keeps 99.9% of 1000 values from rounding up to rank 1000.
        const auto rank = std::max<std::uint64_t>(1, static_cast<std::uint64_t>(std::ceil(p * count_ / 100.0 * (1 - 1e-12))));
        std::uint64_t seen = 0;
        for (std::size_t i = bucket_of(min_); i < kBuckets; ++i) {
            seen += counts_[i];
            if (seen >= rank) return std::clamp(bucket_middle(i), min_, max_);
        }
        return max_;
    }

private:
    static constexpr unsigned kSubBits = 5;
    static constexpr unsigned kTopExponent = 40;
    static constexpr std::size_t kSub = std::size_t{1} << kSubBits;
    static constexpr std::size_t kBuckets = (kTopExponent - kSubBits + 2) * kSub;

    static std::size_t bucket_of(std::uint64_t v) {
        if (v < kSub) return static_cast<std::size_t>(v);
        const unsigned e = std::bit_width(v) - 1;  // v is in [2^e, 2^(e+1))
        if (e > kTopExponent) return kBuckets - 1;
        return (e - kSubBits + 1) * kSub + ((v >> (e - kSubBits)) & (kSub - 1));
    }

    static std::uint64_t bucket_middle(std::size_t i) {
        if (i < kSub) return i;
        const unsigned shift = static_cast<unsigned>(i / kSub) - 1;  // the bucket is 2^shift wide
        const std::uint64_t low = (kSub + i % kSub) << shift;
        return low + (std::uint64_t{1} << shift) / 2;
    }

    std::vector<std::uint64_t> counts_ = std::vector<std::uint64_t>(kBuckets);
    std::uint64_t count_ = 0;
    std::uint64_t min_ = UINT64_MAX;
    std::uint64_t max_ = 0;
};

// ---------------------------------------------------------------------------
// Stage 5: MpscQueue, Vyukov's bounded queue with a sequence number per slot.
//
// Slot i starts with turn == i. A producer that claims position p (by moving
// enqueue_pos_ with a CAS) waits for turn == p, writes, and sets turn = p + 1.
// The consumer waits for turn == p + 1, reads, and sets turn = p + N, which is
// the next lap's turn for that slot. Producers never wait for each other
// except through that one CAS.
// ---------------------------------------------------------------------------
template <class T, std::size_t N>
class MpscQueue {
    static_assert(valid_capacity<N>, "N must be a power of two between 2 and 2^20");

public:
    MpscQueue() {
        for (std::size_t i = 0; i < N; ++i) cells_[i].turn.store(i, std::memory_order_relaxed);
    }

    static constexpr std::size_t capacity() { return N; }

    bool try_push(const T& value) {
        std::size_t pos = enqueue_pos_.load(std::memory_order_relaxed);
        for (;;) {
            Cell& cell = cells_[pos & kMask];
            const std::size_t turn = cell.turn.load(std::memory_order_acquire);
            const auto lag = static_cast<std::ptrdiff_t>(turn - pos);
            if (lag == 0) {
                if (enqueue_pos_.compare_exchange_weak(pos, pos + 1, std::memory_order_relaxed)) {
                    cell.value = value;
                    cell.turn.store(pos + 1, std::memory_order_release);
                    return true;
                }  // lost the race: the CAS reloaded pos, try again
            } else if (lag < 0) {
                return false;  // the slot still holds an item from the previous lap: full
            } else {
                pos = enqueue_pos_.load(std::memory_order_relaxed);  // another producer got here first
            }
        }
    }

    // Consumer thread only.
    std::optional<T> try_pop() {
        const std::size_t pos = dequeue_pos_.load(std::memory_order_relaxed);
        Cell& cell = cells_[pos & kMask];
        if (cell.turn.load(std::memory_order_acquire) != pos + 1) return std::nullopt;
        std::optional<T> value{std::move(cell.value)};
        cell.turn.store(pos + N, std::memory_order_release);
        dequeue_pos_.store(pos + 1, std::memory_order_relaxed);
        return value;
    }

    // Approximate while threads run.
    std::size_t size() const {
        const std::size_t head = dequeue_pos_.load(std::memory_order_acquire);
        const std::size_t tail = enqueue_pos_.load(std::memory_order_acquire);
        return std::min(tail - head, N);
    }

private:
    // One cell per cache line: producers filling neighbouring cells would otherwise fight over a line
    // (measured: about 1.7 times faster with 4 producers).
    struct alignas(kCacheLine) Cell {
        std::atomic<std::size_t> turn;
        T value;
    };
    static constexpr std::size_t kMask = N - 1;

    const std::unique_ptr<Cell[]> cells_ = std::make_unique<Cell[]>(N);
    alignas(kCacheLine) std::atomic<std::size_t> enqueue_pos_{0};
    alignas(kCacheLine) std::atomic<std::size_t> dequeue_pos_{0};
};

// ---------------------------------------------------------------------------
// Stage 6: Broadcast, in the style of the LMAX Disruptor.
//
// The publisher owns one sequence (items published). Every subscriber owns one
// (items consumed). The publisher may reuse a slot only when the slowest
// subscriber has moved past it; a subscriber may read a slot only when the
// publisher's sequence has passed it.
// ---------------------------------------------------------------------------
template <class T, std::size_t N>
class Broadcast {
    static_assert(valid_capacity<N>, "N must be a power of two between 2 and 2^20");

public:
    static constexpr std::size_t kMaxSubscribers = 16;

    class Cursor {
    public:
        std::optional<T> try_next() {
            if (next_ == seen_published_) {
                seen_published_ = owner_->published_.load(std::memory_order_acquire);
                if (next_ == seen_published_) return std::nullopt;
            }
            // Copy, not move: the other subscribers read the same slot.
            std::optional<T> value{owner_->slots_[next_ & kMask]};
            owner_->gates_[index_].consumed.store(++next_, std::memory_order_release);
            return value;
        }

    private:
        friend class Broadcast;
        Cursor(Broadcast* owner, std::size_t index, std::size_t start)
            : owner_(owner), index_(index), next_(start), seen_published_(start) {}

        Broadcast* owner_;
        std::size_t index_;
        std::size_t next_;
        std::size_t seen_published_;
    };

    // Call before publishing starts. Throws std::length_error beyond 16 subscribers.
    Cursor subscribe() {
        std::lock_guard lock(subscribe_mutex_);
        const std::size_t index = subscriber_count_.load(std::memory_order_relaxed);
        if (index == kMaxSubscribers) throw std::length_error("Broadcast: at most 16 subscribers");
        const std::size_t start = published_.load(std::memory_order_acquire);
        gates_[index].consumed.store(start, std::memory_order_relaxed);
        subscriber_count_.store(index + 1, std::memory_order_release);
        return Cursor(this, index, start);
    }

    // Publisher thread only. False when the slowest subscriber is N messages behind.
    bool try_publish(const T& value) {
        const std::size_t head = published_.load(std::memory_order_relaxed);
        if (head - slowest_ >= N) {
            slowest_ = slowest_consumed(head);
            if (head - slowest_ >= N) return false;
        }
        slots_[head & kMask] = value;
        published_.store(head + 1, std::memory_order_release);
        return true;
    }

    static constexpr std::size_t capacity() { return N; }

private:
    struct alignas(kCacheLine) Gate {
        std::atomic<std::size_t> consumed{0};
    };
    static constexpr std::size_t kMask = N - 1;

    std::size_t slowest_consumed(std::size_t head) const {
        const std::size_t n = subscriber_count_.load(std::memory_order_acquire);
        std::size_t slowest = head;  // with no subscribers nothing holds a slot back
        for (std::size_t i = 0; i < n; ++i) slowest = std::min(slowest, gates_[i].consumed.load(std::memory_order_acquire));
        return slowest;
    }

    const std::unique_ptr<T[]> slots_ = std::make_unique<T[]>(N);
    std::array<Gate, kMaxSubscribers> gates_;
    std::mutex subscribe_mutex_;
    std::atomic<std::size_t> subscriber_count_{0};
    alignas(kCacheLine) std::atomic<std::size_t> published_{0};
    std::size_t slowest_ = 0;  // publisher's cached minimum of the gates
};

// ---------------------------------------------------------------------------
// Stages 7-8: Bus, named topics over one byte ring per subscriber.
//
// A full ring throws away its older half at once: one big hole for the reader
// instead of many small ones.
// That means both threads move head_: the reader when it takes a
// message, the publisher when it throws one away. Whoever wins the
// compare_exchange on head_ owns that message.
// ---------------------------------------------------------------------------
inline constexpr std::size_t kMaxTopicLength = 64;
inline constexpr std::size_t kMaxPayload = 65536;

inline bool valid_topic(std::string_view topic) {
    if (topic.empty() || topic.size() > kMaxTopicLength) return false;
    return std::all_of(topic.begin(), topic.end(), [](char c) {
        return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '_' || c == '.' || c == '-';
    });
}

class Bus {
    // Messages lie in 8-byte words: one word with the length, then the payload, rounded up to whole words.
    // The words are atomic because the publisher may write over a message while the reader copies it. The
    // reader notices when it tries to move head_, throws the copy away and starts again.
    class ByteRing {
    public:
        explicit ByteRing(std::size_t bytes)
            : size_(std::bit_ceil(std::max<std::size_t>(bytes, 16))), words_(std::make_unique<Word[]>(size_ / kWord)) {}

        bool fits(std::size_t length) const { return record_size(length) <= size_; }

        // Publisher only, and only for a message that fits(). Returns how many old messages it threw away.
        std::uint64_t push(std::string_view message) {
            const std::size_t need = record_size(message.size());
            const std::size_t tail = tail_.load(std::memory_order_relaxed);
            std::size_t head = head_.load(std::memory_order_acquire);
            std::uint64_t lost = 0;
            const std::size_t keep = size_ - (tail - head) < need ? std::min(size_ / 2, size_ - need) : size_ - need;
            while (tail - head > keep) {
                const std::size_t next = head + record_size(word(head).load(std::memory_order_relaxed));
                if (head_.compare_exchange_strong(head, next, std::memory_order_acq_rel)) {
                    head = next;
                    ++lost;
                }  // else the reader took that message first, and head now holds the new value
            }
            std::atomic_thread_fence(std::memory_order_release);  // a reader that sees a new word also sees the new head_
            word(tail).store(message.size(), std::memory_order_relaxed);
            for (std::size_t done = 0; done < message.size(); done += kWord) {
                std::uint64_t piece = 0;
                std::memcpy(&piece, message.data() + done, std::min(kWord, message.size() - done));
                word(tail + kWord + done).store(piece, std::memory_order_relaxed);
            }
            tail_.store(tail + need, std::memory_order_release);
            return lost;
        }

        // Reader only.
        bool pop(std::string& out) {
            for (;;) {
                std::size_t head = head_.load(std::memory_order_acquire);
                if (head == tail_.load(std::memory_order_acquire)) return false;
                const std::uint64_t length = word(head).load(std::memory_order_relaxed);
                if (length > size_) continue;  // already written over
                out.resize(length);
                for (std::size_t done = 0; done < length; done += kWord) {
                    const std::uint64_t piece = word(head + kWord + done).load(std::memory_order_relaxed);
                    std::memcpy(out.data() + done, &piece, std::min<std::size_t>(kWord, length - done));
                }
                std::atomic_thread_fence(std::memory_order_acquire);
                if (head_.compare_exchange_strong(head, head + record_size(length), std::memory_order_acq_rel)) return true;
            }
        }

    private:
        using Word = std::atomic<std::uint64_t>;
        static constexpr std::size_t kWord = sizeof(std::uint64_t);

        static std::size_t record_size(std::size_t length) { return kWord + (length + kWord - 1) / kWord * kWord; }
        Word& word(std::size_t position) { return words_[(position & (size_ - 1)) / kWord]; }

        const std::size_t size_;
        const std::unique_ptr<Word[]> words_;
        alignas(kCacheLine) std::atomic<std::size_t> head_{0};
        alignas(kCacheLine) std::atomic<std::size_t> tail_{0};
    };

    struct Slot {
        explicit Slot(std::size_t bytes) : ring(bytes) {}
        ByteRing ring;
        std::atomic<std::uint64_t> dropped{0};
    };

public:
    class Subscriber {
    public:
        bool try_receive(std::string& out) { return slot_->ring.pop(out); }
        std::uint64_t dropped() const { return slot_->dropped.load(std::memory_order_relaxed); }

    private:
        friend class Bus;
        explicit Subscriber(Slot* slot) : slot_(slot) {}
        Slot* slot_;
    };

    explicit Bus(std::size_t bytes) : ring_bytes_(bytes) {}

    // Before publishing starts. An invalid topic gives a subscriber that never receives anything.
    Subscriber subscribe(std::string_view topic) {
        slots_.push_back(std::make_unique<Slot>(ring_bytes_));
        Slot* slot = slots_.back().get();
        if (valid_topic(topic)) routes_[std::string(topic)].push_back(slot);
        return Subscriber(slot);
    }

    // Never waits. Returns the number of subscribers whose ring took the message.
    std::size_t publish(std::string_view topic, std::string_view payload) {
        if (!valid_topic(topic) || payload.size() > kMaxPayload) return 0;
        const auto route = routes_.find(topic);
        if (route == routes_.end()) return 0;
        std::size_t reached = 0;
        for (Slot* slot : route->second) {
            const bool fits = slot->ring.fits(payload.size());
            const std::uint64_t lost = fits ? slot->ring.push(payload) : 1;
            if (lost != 0) slot->dropped.fetch_add(lost, std::memory_order_relaxed);
            reached += fits;
        }
        return reached;
    }

private:
    struct TopicHash {
        using is_transparent = void;  // lets find() take a string_view without building a string
        std::size_t operator()(std::string_view s) const { return std::hash<std::string_view>{}(s); }
    };

    std::size_t ring_bytes_;
    std::vector<std::unique_ptr<Slot>> slots_;
    std::unordered_map<std::string, std::vector<Slot*>, TopicHash, std::equal_to<>> routes_;
};

// Tests name the subscriber type bus::Subscriber.
using Subscriber = Bus::Subscriber;

}  // namespace bus
