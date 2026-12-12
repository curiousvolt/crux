## What you are building

Your `Ring` allows one producer. Real programs often have several threads that all want to send into one place: for example four network threads feeding one worker. This is **MPSC**: multiple producers, single consumer. You will write a second queue class, `MpscQueue`, where any number of threads may push at the same time, still without a mutex.

## The idea

First see why the stage 2 ring cannot do it. Two producer threads share the `tail` counter. Both read `tail = 5`, both write their item into slot 5, both store 6. One item is lost, and the slot may hold a mix. A real run: two threads each pushed a million numbers into a stage 2 `Ring`. Two million items went in and two million came out, but in one run about 1,500 values came out twice, and other values never arrived. It was the same in three runs.

The producers need a way to **claim** a slot so that two of them never get the same one. The tool is **compare and swap**, called CAS. In C++ it is `compare_exchange_weak(expected, desired)` on an atomic. It does this in one indivisible step: if the atomic equals `expected`, set it to `desired` and return `true`. Otherwise load the current value into `expected` and return `false`. A claim looks like this:

```cpp
std::size_t pos = enqueue_pos.load(std::memory_order_relaxed);
while (true) {
    if (enqueue_pos.compare_exchange_weak(pos, pos + 1, std::memory_order_relaxed)) break;
    // another thread won; pos now holds the new value, try again
}
// position pos is mine
```

At most one thread succeeds for each value of `pos`. The losers retry with the fresh value. "Weak" means it may fail now and then for no reason, which is fine inside a loop.

Claiming a position is not enough. After you have the position, you write your item into the slot, and the consumer must not read the slot before you finish. And a producer must not claim a slot that still holds an unread item from the previous lap. A design by Dmitry Vyukov solves both with one extra number per slot, a **turn**. Each slot (call it a cell) has an atomic `turn`. Cell `i` starts with `turn = i`. With a ring of `N` cells:

| `turn` of the cell at `pos & (N-1)` | Meaning for a producer that wants `pos` |
|---|---|
| equal to `pos` | The cell is free for this lap. Try to claim `pos` with CAS. |
| less than `pos` | The cell still holds an item from the last lap. The queue is full. Return `false`. |
| greater than `pos` | Another producer already took this position. Reload `enqueue_pos` and retry. |

After a producer wins the claim, it writes the item, then stores `turn = pos + 1` with release. The consumer, at position `pos`, looks at the cell. If `turn == pos + 1` the item is ready: it takes the item, then stores `turn = pos + N` with release. That is exactly the value a producer wants one lap later. If `turn` is anything else the queue is empty.

Worked example, `N = 4`. Cells start with turns 0, 1, 2, 3. Producer A claims position 0 and producer B claims position 1. B finishes first and sets cell 1 to turn 2. The consumer wants position 0, whose turn is still 0, so it waits: items come out in claim order, not in finish order. A finishes, sets cell 0 to turn 1, and the consumer reads it, then sets cell 0 to turn 4. Now position 4 (which is cell 0 again) is free for a producer.

Items from one producer come out in that producer's order, because a producer claims its positions one after another, each higher than the last.

The `turn` values grow forever, like the counters of stage 1. To compare them when they may wrap, subtract and convert the result to a signed number: `static_cast<std::ptrdiff_t>(turn - pos)`.

Now speed. If two neighbouring cells share a cache line (stage 3), producers writing neighbouring cells fight over it. So each cell should be aligned to 64 bytes with `alignas(64)`, and the two position counters get their own lines too. Measured, with 4 producer threads and one consumer, ring of 1024, best of 3, million items per second: mutex plus `std::deque` (full when it has 1024) 3.7, cells padded 19.6, cells not padded 11.2. Padding made it about 1.7 times faster. For comparison, [rigtorp::MPMCQueue](https://github.com/rigtorp/MPMCQueue), a widely used queue built on the same idea of a turn number per cell, measured 13 to 14 million on the same machine with each thread on its own core, and the course's reference MpscQueue 23. A queue for one consumer can beat a queue for many consumers, because the consumer needs no atomic claim. Your numbers will differ.

One honest limit: this queue is lock-free for claiming, but a producer that is stopped by the operating system between its claim and its `turn` store blocks the consumer at that cell, and every item behind it waits.

## Your task

In `bus.hpp`, in `namespace bus`:

```cpp
template <class T, std::size_t N> class MpscQueue
```

It has the same members as `Ring`: `bool try_push(const T&)`, `std::optional<T> try_pop()`, `std::size_t size() const` (may be approximate while threads run) and `static constexpr std::size_t capacity()`. The same limits for `N` hold: a power of two from 2 to 2^20, checked with `static_assert`.

1. Any number of threads may call `try_push` at once. Exactly one thread calls `try_pop`.
2. `try_push` returns `false` when full, and never waits for another thread's push to finish, except through the CAS retry.
3. No `std::mutex`.
4. Each producer's items come out in that producer's order. Nothing is lost or repeated.
5. The queue must give the cells their initial `turn` values in the constructor.

## How it is tested

The test compiles its own program that includes your `bus.hpp`:

```
g++ -std=c++20 -O2 -pthread -static -Wall -I <your folder> <file>.cpp -o <exe> -lws2_32
```

It starts 4 producer threads and one consumer. Each producer sends numbers marked with its own id, and the consumer checks the count and each producer's order. Then it measures items per second against rigtorp::MPMCQueue with capacity 1024, which it downloads from GitHub at a fixed commit (SHA-256 checked, kept in `~/.crux/vendor`). Each thread is pinned to its own core. It runs 5 pairs, measuring rigtorp's queue and yours one right after the other, alternating who goes first, and judges the median of the 5 ratios: yours must reach at least half of rigtorp's rate. The test's wait loops call `std::this_thread::yield()`.

## Common mistakes

- A `turn` that is not 64-byte aligned, so you lose the speedup. It may still pass, but it will be closer to the limit.
- Comparing turns as unsigned numbers. Use the signed difference.
- Storing `turn = pos + 1` with `relaxed`. It must be `release`, and the consumer's read must be `acquire`.
- Letting the consumer set `turn = pos + 1` after the pop instead of `pos + N`. The slot is then never free again.
- Reading `enqueue_pos` once and not reloading after a lost race.
- Moving the item out before checking that the `turn` says it is ready.

Remember the earlier warning: x86 forgives some wrong orders, and ARM does not.

## Explain it back

Why can two producers never claim the same position? What does it mean when the `turn` is smaller than `pos`? Why do items from different producers come out in claim order, not finish order?
