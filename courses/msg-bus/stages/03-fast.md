## What you are building

Your ring from stage 2 is correct. This stage asks whether it is also fast, compared with a queue that people really use. The yardstick is [rigtorp::SPSCQueue](https://github.com/rigtorp/SPSCQueue), a widely used open source single-producer single-consumer queue. The test downloads it from GitHub, compiles it into the same program as yours and measures both on the same two cores, one after the other. To pass, your `Ring<std::uint64_t, 1024>`:

- moves at least **half as many items per second** as rigtorp's queue, and
- has a median **round trip** at most **1.5 times** rigtorp's. In a round trip, one thread sends a number through one ring and the other thread sends it back through a second ring.

You change only how `bus.hpp` is written. The members stay the same.

Also, the test checks the layout directly: the class must be aligned to 128 bytes, so that the two published indices and each thread's private fields can each sit in a 128-byte block of their own.

## The idea

There are two numbers here, and they measure different things. **Throughput** asks how many items per second get through when the producer never stops. **Latency** asks how long one item takes to reach the other thread. A queue can be good at one and poor at the other.

On the author's Ryzen 7 7840HS laptop, with each thread pinned to its own core, the variants below were measured. Every one passes stage 2. The numbers are yours divided by rigtorp's, so 1.00 means as good as rigtorp's.

| Variant | Speed (higher is better) | Round trip (lower is better) |
|---|---|---|
| `std::mutex` inside the ring | 0.14 | far over |
| Atomics with the default `seq_cst` order | 0.08 to 0.14 | 1.2 to 1.3 |
| Release and acquire, `std::this_thread::yield()` when full or empty | 0.8 to 2.0 | 1.8 to 2.8 |
| Release and acquire, both indices on one cache line, no cached copy | 0.64 to 0.67 | 1.26 to 1.40 |
| Release and acquire, indices on separate lines, cached copies on the same line as the index | about 0.9 | about 1.5 |
| Release and acquire with the layout you will build | 0.77 to 0.94 | 1.00 to 1.04 |

Three things to notice. The default `seq_cst` order costs a lot: on x86 a `seq_cst` store makes the core finish every earlier write before it goes on. Yielding when the ring is empty looks fast on throughput, because it batches items, but each yield is a call into Windows, and the round trip almost doubles. Where each field sits in memory decides the round trip.

Your numbers will differ. They depend on the machine and on what else is running. That is why the test compares with rigtorp's queue on your machine, in the same run, instead of using fixed numbers.

**Cache lines.** A core does not read single bytes from main memory. It reads and writes blocks of 64 bytes, called **cache lines**, in its own small, fast memory. When one core writes to a line, every other core that holds a copy must throw it away and fetch it again. That fetch takes tens of nanoseconds, many times longer than an addition. Many x86 processors also fetch the neighbouring line with the one you asked for, so data that different threads write should be kept 128 bytes apart.

## Questions that lead to the design

- For each push, the producer must check that the ring is not full, which means reading `head`, which the consumer keeps writing. Most of the time the answer is "plenty of room". Could the producer keep its own copy of `head` and reload the real one only when the copy says full? Why is an old copy of `head` still safe to use? (Think about which direction the error goes.)
- The consumer spins on `tail`, so the line that holds `tail` is read by another core all the time. If the producer's own private fields share that line, what does every push cost?
- The test requires the blocks to be 128 bytes apart. What do you put in each block, and which thread may touch it?
- Could the `yield()` calls in your stage 2 code be what slows the round trip? Where would waiting be better placed: inside the queue, or in the caller?

## Your task

Make `Ring` fast, with the same members and rules as stage 2:

1. Keep release and acquire. Do not use the default order anywhere.
2. Each thread has a private copy of its own index and a cached copy of the other side's index. The real other index is read only when the cached copy says full or empty.
3. The two published indices and the two private blocks each sit in their own 128-byte block. The class must be aligned to 128 bytes.
4. Optional: unused slots at each end of the slot array, so that the slots share no cache line with other heap data.
5. `try_push` and `try_pop` never call `yield()` or sleep. Waiting is the caller's job.

The standard also offers `std::hardware_destructive_interference_size`. With g++ it gives a warning in a header, so write the number directly.

## How it is tested

The test downloads `SPSCQueue.h` from a fixed commit of rigtorp/SPSCQueue on GitHub, checks its SHA-256 hash and keeps it in `~/.crux/vendor`, so it needs the internet only once. It compiles one program with your `bus.hpp` and rigtorp's header:

```
g++ -std=c++20 -O2 -pthread -static -Wall -I <your folder> <file>.cpp -o <exe> -lws2_32
```

It first checks the layout: the class alignment must be at least 128 bytes. Then it pins the two threads to two separate physical cores, warms up, and runs 5 pairs. In each pair it measures rigtorp's queue and yours on the same cores, one right after the other (who goes first alternates): 10 million items for speed, then 100,000 round trips for latency, timed with the CPU's cycle counter. It divides yours by rigtorp's within each pair and judges the median of the 5 ratios, so a slow moment of the machine hits both halves of a pair and cancels out. The message shows both queues' numbers and both ratios.

## Common mistakes

- Forgetting the memory order argument. `tail_.store(x)` uses `seq_cst`.
- Padding only one of the two indices, or putting a private field in the same block as a published index.
- Reloading the real index on every call, which removes the benefit of the cached copy.
- Calling `yield()` or sleeping inside `try_push` or `try_pop`.
- Using a cached copy that the other thread also writes. Each copy belongs to one thread only.
- Measuring with `-O0`. Always check speed with `-O2`.

## How real systems do it

rigtorp's SPSCQueue, which this stage measures against, uses the same ideas: acquire and release, cached copies of the other index, and padding that keeps the threads' fields apart. The LMAX Disruptor paper (section 2.4, Cache Lines) explains why false sharing, two threads writing one line, hurts performance. The cppreference page on `hardware_destructive_interference_size` gives an example where the padded version runs about six times faster. The trade-off is memory: padding wastes space, and the cached copies must be kept carefully so they are only a hint, never a promise. Some systems also pin threads to cores, as the test does, because a thread that moves between cores loses its cache.

## Explain it back

What is a cache line, and why does a write on one core slow a read on another core? Why is a stale cached `head` safe for the producer? Why does the producer keep a private copy of its own index when `tail_` already holds it? Why did yielding help throughput but hurt the round trip?
