## What you are building

You have a queue and you know it is fast in items per second. But speed has two sides. **Throughput** is how many items pass per second. **Latency** is how long one item takes from start to finish. A bus can have high throughput and still make some messages wait. This stage builds the tool to see that: a clock function `now_ns()` and a class `Histogram` that records many time measurements and reports percentiles.

Both go in `bus.hpp`, in `namespace bus`.

## The idea

Say you time 10 messages, in nanoseconds (one billionth of a second): 100, 200, 200, 300, 300, 300, 400, 500, 900, 40000. The average is 4,320. That number describes none of them. Nine messages took 900 or less, and one was a rare slow one. In low-latency work the rare slow one is often the thing that matters, so we do not report averages. We report **percentiles**.

The p-th percentile is the smallest recorded value `v` such that at least p percent of all values are less than or equal to `v`. For the ten values above:

| Percentile | Meaning | Answer |
|---|---|---|
| p0 | the minimum | 100 |
| p50 | the median | 300 |
| p90 | 9 of 10 values are at or below it | 900 |
| p99 | 99 percent, so all 10 | 40000 |
| p100 | the maximum | 40000 |

The recipe: the **rank** is `ceil(p / 100 * count)`, but at least 1. Sort the values and take the one in place `rank`. For p50 of 10 values the rank is 5, the fifth value, 300.

Storing every value and sorting works for ten values, not for a billion. The memory would grow with the count. The trick used by HdrHistogram (a well known tool, see the reading list) is to count instead of store. Keep an array of **buckets**. Each bucket is a counter for one range of values. Recording a value means finding its bucket and adding 1. The memory never grows, and a percentile is found by walking the buckets from the smallest, adding the counts, until the sum reaches the rank.

How wide should the buckets be? The rules for you:

- Values up to 1,000,000 must be exact. The easy way is one bucket per value. A range of 0 to 2^20 - 1 (1,048,576 values) covers it. That is a million counters, about 8 MB of `std::uint64_t`. So keep them in a `std::vector`, not in a local array, or you will crash the stack.
- Above that, a result within 1 percent is enough, up to 2^40 (about 1.1e12 ns, 18 minutes). Cut each range between two powers of two into 256 equal buckets. A bucket is then at most 1/256 of its values, which is 0.4 percent. `std::bit_width(v)` from `<bit>` gives you the power of two that `v` is under, and shifting `v` right gives the bucket inside it.
- To answer, give the highest value the bucket can hold, but never go below the smallest recorded value or above the largest. Keep `min` and `max` as separate plain variables.

Now the clock. `std::chrono::steady_clock` is a clock that only goes forward, so it is right for measuring intervals. `now_ns()` must return its time as a count of nanoseconds in a `std::uint64_t`. The zero point is not important, only differences are.

The clock is coarser than you may think. On this machine, a small program read the clock in a loop until it had seen 2000 changes. 1940 steps were exactly 100 ns, and the rest were 200 ns or more. The clock moves in steps of 100 ns. Of 100,000 pairs of readings taken back to back, 48,791 pairs were equal. One call to `now_ns()` costs about 50 ns. So a time of 200 ns means "between 100 and 300", and anything much shorter than 100 ns cannot be timed one by one. Time many operations and divide, or accept the steps. Your machine may differ.

## Your task

In `namespace bus`:

```cpp
std::uint64_t now_ns();   // steady clock, in nanoseconds
class Histogram {
public:
    void record(std::uint64_t ns);
    std::uint64_t count() const;
    std::uint64_t percentile(double p) const;  // p in [0, 100]
    std::uint64_t max() const;
    std::uint64_t min() const;
};
```

1. `percentile(p)` follows the definition above. `percentile(0)` is the minimum, `percentile(100)` the maximum.
2. With nothing recorded, `count()`, `min()`, `max()` and `percentile(p)` all return 0.
3. Values up to 1,000,000: every answer is exact. Values above, up to 2^40: within 1 percent of the true answer.
4. Memory does not grow with `count()`.
5. Recording is cheap, a few operations and no allocation. One thread records at a time.

## How it is tested

The test compiles a program that includes your `bus.hpp`:

```
g++ -std=c++20 -O2 -pthread -static -Wall -I <your folder> <file>.cpp -o <exe> -lws2_32
```

It records known values, such as the ten above, small and large, in different orders and in large numbers, and compares your percentiles with the exact ones. It also uses `now_ns()`, so make sure it never goes backward and counts real nanoseconds, not clock ticks of some other size. Failures show the values recorded, the `p` asked and both answers.

## Common mistakes

- Taking the rank as `p / 100 * count` rounded down. For p99 of 10 values that gives 9 and an answer of 900 instead of 40000.
- A rank of 0 for `p = 0`. Make the rank at least 1.
- Returning the bucket's low edge instead of its high edge, so that an answer is below a recorded value.
- Returning a bucket edge past the real maximum. Clamp to `min` and `max`.
- A local `std::uint64_t counts[1 << 20]`, which overflows the stack.
- Using `system_clock`, which can jump when someone changes the time.

## Explain it back

Why is the average a bad way to describe the slow messages? Why does a histogram use the same memory for a billion samples as for ten? What does a result of 200 ns mean on a clock that moves in steps of 100 ns?
