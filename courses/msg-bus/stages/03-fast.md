## What you are building

Your ring from stage 2 is correct. This stage asks whether it is also fast, compared with a queue that people really use. The yardstick is [rigtorp::SPSCQueue](https://github.com/rigtorp/SPSCQueue), a widely used open source single-producer single-consumer queue. The test downloads it from GitHub, compiles it into the same program as yours and measures both on the same two cores, one after the other. To pass, your `Ring<std::uint64_t, 1024>`:

- moves at least **half as many items per second** as rigtorp's queue, and
- has a median **round trip** at most **1.5 times** rigtorp's. In a round trip, one thread sends a number through one ring and the other thread sends it back through a second ring.

You change only how `bus.hpp` is written. The members stay the same.

## The idea

There are two numbers here, and they measure different things. **Throughput** asks how many items per second get through when the producer never stops. **Latency** asks how long one item takes to reach the other thread. A queue can be good at one and poor at the other.

Here are real measurements from a Ryzen 7 7840HS laptop, each thread pinned to its own core. Every variant passes stage 2. The numbers are yours divided by rigtorp's, measured side by side, so 1.00 means as good as rigtorp's.

| Variant | Speed (higher is better) | Round trip (lower is better) |
|---|---|---|
| `std::mutex` inside the ring | 0.14 | far over |
| Atomics with the default `seq_cst` order | 0.08 to 0.14 | 1.2 to 1.3 |
| Release and acquire, `std::this_thread::yield()` when full or empty | 0.8 to 2.0 | 1.8 to 2.8 |
| Release and acquire, both indices on one cache line, no cached copy | 0.64 to 0.67 | 1.26 to 1.40 |
| Release and acquire, indices on separate lines, cached copies on the same line as the index | about 0.9 | about 1.5 |
| The layout below, the same as rigtorp's | 0.77 to 0.94 | 1.00 to 1.04 |

Three lessons are in the table. First, the default `seq_cst` order costs a lot: on x86 a `seq_cst` store makes the core finish every earlier write before going on. Second, yielding when the ring is empty looks fast on throughput, because it batches items, but each yield is a call into Windows, and the round trip almost doubles. Third, where each field sits in memory decides the round trip.

Your numbers will differ. They depend on the machine and on what else is running. That is why the test compares with rigtorp's queue on your machine, in the same run, instead of using fixed numbers.

Now the layout. It rests on one fact about the processor.

**Cache lines.** A core does not read single bytes from main memory. It reads and writes blocks of 64 bytes, called **cache lines**, in its own small fast memory, the cache. When one core writes to a line, every other core that holds a copy must throw it away and fetch it again. That fetch takes tens of nanoseconds, many times longer than an addition. On x86 the core also fetches the neighbouring line, so in practice keep data of different threads **128 bytes** apart.

**Trick 1: a cached copy of the other index.** For each push the producer must check that the ring is not full, which means reading `head`, which the consumer keeps writing. Most of the time the answer is "plenty of room". So the producer keeps its own plain copy of `head` (`cached_head`) and only reloads the real `head` when the copy says "full". The consumer does the same with `tail`. The copy may be old, but an old `head` is always smaller than the real one, so a "not full" answer from the copy is still true.

**Trick 2: a private copy of your own index.** The consumer spins on `tail_`, so the line holding `tail_` is constantly being read by the other core. If the producer's private fields (`cached_head`, its own index) sit on that same line, every push has to take the line back first. So the producer keeps a plain private copy of its own index too, and reads only that.

**Trick 3: four separate blocks.** Put each published atomic index alone on its own block, and each thread's private fields on another block:

```cpp
static constexpr std::size_t kLine = 128;
alignas(kLine) std::atomic<std::size_t> head_{0};          // published by the consumer
struct alignas(kLine) { std::size_t head, cached_tail; } r_{};   // the consumer's private fields
alignas(kLine) std::atomic<std::size_t> tail_{0};          // published by the producer
struct alignas(kLine) { std::size_t tail, cached_head; } w_{};   // the producer's private fields
```

`alignas(128)` makes the variable start at an address that is a multiple of 128. In `try_push` the producer reads `w_.tail` (not `tail_`), writes the slot, updates `w_.tail`, and then stores `tail_` with release. `try_pop` mirrors it. A private copy of the slots pointer in each block saves one more shared read. Read rigtorp's `SPSCQueue.h`: the comments at the bottom explain each field.

## Your task

Make `Ring` fast, with the same members and rules as stage 2. As a plan:

1. Use release and acquire, not the default order.
2. Add a cached copy of the other side's index, and reload the real one only when the copy says full or empty.
3. Add a private copy of each side's own index, and lay the fields out in four 128-byte blocks as above.
4. Optional: put a few unused slots at each end of the slot array, so it shares no cache line with other heap data.

The standard also offers `std::hardware_destructive_interference_size`. With g++ it gives a warning in a header, so write the number directly.

## How it is tested

The test downloads `SPSCQueue.h` from a fixed commit of rigtorp/SPSCQueue on GitHub, checks its SHA-256 hash and keeps it in `~/.crux/vendor`, so it needs the internet only once. It compiles one program with your `bus.hpp` and rigtorp's header:

```
g++ -std=c++20 -O2 -pthread -static -Wall -I <your folder> <file>.cpp -o <exe> -lws2_32
```

It pins the two threads to two separate physical cores, warms up, then runs 5 pairs. In each pair it measures rigtorp's queue and yours on the same cores, one right after the other (who goes first alternates): 10 million items for speed, then 100,000 round trips for latency, timed with the CPU's cycle counter. It divides yours by rigtorp's within each pair and judges the median of the 5 ratios, so a slow moment of the machine hits both halves of a pair and cancels out. The message shows both queues' numbers and both ratios.

## Common mistakes

- Forgetting the memory order argument. `tail_.store(x)` uses `seq_cst`.
- Padding only one of the two counters, or putting a private field on the same line as a published index.
- Reloading the real index on every call, which cancels trick 1.
- Calling `yield()` or sleeping inside `try_push` or `try_pop`. Waiting is the caller's choice, not the queue's.
- Using a cached copy that you also update from the other thread. The copy belongs to one thread only.
- Measuring with `-O0`. Always check speed with `-O2`.

## Explain it back

What is a cache line, and why does a write on one core slow a read on another core? Why is a stale cached `head` safe for the producer? Why does the producer keep a private copy of its own index when `tail_` already holds it? Why did yielding help throughput but hurt the round trip?
