## What you are building

Your `Ring` allows one producer. Real programs often have several threads that all send into one place: for example four network threads feeding one worker. This is **MPSC**: multiple producers, single consumer. You will write a second queue class, `MpscQueue`, where any number of threads may push at the same time, still without a mutex.

## The problem

Two producer threads sharing the stage 2 ring break it. Both read `tail = 5`, both write their item into slot 5, both store 6. One item is lost, and the slot may hold a mix. A real run: two threads each pushed a million numbers into a stage 2 `Ring`. Two million items went in and two million came out, but in one run about 1,500 values came out twice, and other values never arrived. It was the same in three runs.

So a producer must **claim** a position that no other producer has, and it must not claim a slot that still holds an unread item from the previous lap of the circle. A position is claimed with a **compare and swap** (CAS): `compare_exchange_weak(expected, desired)` on an atomic. It does this as one indivisible step. If the atomic equals `expected`, it becomes `desired` and the call returns `true`. Otherwise it loads the current value into `expected` and returns `false`. A failed CAS is the signal to try again with the new value.

## Invariants to design around

Each cell (one slot of the array) has an atomic `turn` number, and cell `i` starts with `turn = i`. Work out the rules from these questions:

- A producer that wants position `pos` looks at the cell for `pos`. What value of `turn` means the cell is free for this lap? What value means the cell still holds an item from the last lap, so the queue is full? What value means another producer already took this position?
- Once a producer has claimed a position, what must it store in the cell, and with which memory order, so that the consumer sees the item? Why must the item be written before that store?
- What must the consumer store in the cell after it has read the item, so that the cell is free for the producer one lap later? Why is that value not the same as the one the consumer waits for?
- If `turn` values keep growing, how do you compare them safely when they may wrap? (Think about subtracting and reading the result as a signed number.)
- Why do items from one producer come out in that producer's order, and items from different producers only in claim order, not in the order they finished?

## Your task

In `bus.hpp`, in `namespace bus`:

```cpp
template <class T, std::size_t N> class MpscQueue
```

It has the same members as `Ring`: `bool try_push(const T&)`, `std::optional<T> try_pop()`, `std::size_t size() const` (may be approximate while threads run) and `static constexpr std::size_t capacity()`. The same limits for `N` hold: a power of two from 2 to 2^20, checked with `static_assert`.

1. Any number of threads may call `try_push` at once. Exactly one thread calls `try_pop`.
2. `try_push` returns `false` when full. It never waits for another thread's push to finish, except through the CAS retry.
3. No `std::mutex`.
4. Each producer's items come out in that producer's order. Nothing is lost or repeated.
5. The cells must start with their initial `turn` values in the constructor.
6. The two position counters, and each cell, must be aligned to 64 bytes, so that each has a cache line of its own. The test checks this on the class.

## How it is tested

The test compiles its own program that includes your `bus.hpp`:

```
g++ -std=c++20 -O2 -pthread -static -Wall -I <your folder> <file>.cpp -o <exe> -lws2_32
```

It checks the alignment first. Then it starts 4 producer threads and one consumer. Each producer sends numbers marked with its own id, and the consumer checks the count and each producer's order. Then it measures items per second against rigtorp::MPMCQueue with capacity 1024, which it downloads from GitHub at a fixed commit (SHA-256 checked, kept in `~/.crux/vendor`). Each thread is pinned to its own core. It runs 5 pairs, measuring rigtorp's queue and yours one right after the other, alternating who goes first, and judges the median of the 5 ratios: yours must reach at least half of rigtorp's rate. The test's wait loops call `std::this_thread::yield()`.

## Common mistakes

- Cells or counters that are not aligned to 64 bytes. The code may still pass, but close to the speed limit.
- Comparing `turn` values as unsigned numbers at the point where they may wrap.
- Publishing a cell with a weaker memory order than the consumer needs to read the item safely. Check both sides of the handover.
- Letting the consumer leave the wrong `turn` value behind. The cell is then never free again.
- Reading `enqueue_pos` once and not reloading it after a lost race.
- Moving the item out before checking that the `turn` says it is ready.

Remember the earlier warning: x86 forgives some wrong orders, and ARM does not.

## How real systems do it

The design here is a bounded queue in which each cell carries its own turn number. rigtorp's MPMCQueue, which the test measures against, also gives each cell a turn number, and it is built for many consumers as well. The LMAX Disruptor paper (sections 2.1 and 2.2) explains why a lock costs so much and why a CAS loop is cheaper, though not free. A queue for one consumer can be faster than one for many, because the consumer needs no claim. The trade-off is that a producer which stops between its claim and its publish blocks the consumer at that cell, so a stalled thread can hold up every item behind it.

## Explain it back

Why can two producers never claim the same position? What does a turn that is smaller than the position tell a producer? Why do items from different producers come out in claim order, not finish order? What happens to the consumer if one producer is paused by the operating system between its claim and its publish, and what would a real system do about it?
