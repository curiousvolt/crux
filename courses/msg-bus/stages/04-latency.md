## What you are building

A bus can have high throughput and still make some messages wait. To see that, you need to measure time for single events. This stage builds the tool for it: a clock function `now_ns()` and a class `Histogram` that records many time measurements and reports percentiles.

Both go in `bus.hpp`, in `namespace bus`.

## The problem

Say you time 10 messages, in nanoseconds (billionths of a second): 100, 200, 200, 300, 300, 300, 400, 500, 900, 40000. The average is 4,320. That number describes none of them. Nine messages took 900 or less, and one was a rare slow one. In low-latency work the rare slow one often matters most, so averages are the wrong summary. Report **percentiles**.

The p-th percentile is the smallest recorded value `v` such that at least p percent of all values are less than or equal to `v`. For the ten values above:

| Percentile | Meaning | Answer |
|---|---|---|
| p0 | the minimum | 100 |
| p50 | the median | 300 |
| p90 | 9 of 10 values are at or below it | 900 |
| p99 | 99 percent, so all 10 | 40000 |
| p100 | the maximum | 40000 |

The **rank** is `ceil(p / 100 * count)`, but at least 1. Sort the values and take the one at that rank.

## Questions that lead to the design

- Storing every value and sorting works for ten values, but not for a billion: memory would grow with the count. What can you store instead, so that memory stays the same however many values you record?
- A bucket holds a count for one range of values. If a bucket covers a range of values, how far off can your answer be? How do you make that error small for big values but exact for small ones?
- Where should the bucket edges go, so that the error is a fixed fraction of the value? (Think of powers of two.) The standard `std::bit_width(v)` from `<bit>` tells you which power of two a value is under.
- Which value should you report for a bucket: its lowest or its highest possible value? What must a reported value never go past?

## The clock

`std::chrono::steady_clock` only goes forward, so it is right for measuring intervals. It is not `system_clock`, which can jump when someone changes the time. `now_ns()` must return its time as a count of nanoseconds in a `std::uint64_t`. Only differences matter, not the zero point.

The clock is coarser than you may think. On the author's machine it moved in steps of 100 ns: a small program read it in a loop until it had seen 2000 changes, and 1940 steps were exactly 100 ns. One call to `now_ns()` costs about 50 ns. So a time of 200 ns means "between 100 and 300". Time many operations and divide, or accept the steps. Your machine may differ.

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
3. Values up to 1,000,000: every answer is exact. Values above, up to 2^40: within 1 percent of the true answer, and never above the largest value recorded.
4. Memory does not grow with `count()`. A large local array will overflow the stack, so use a heap container.
5. Recording is cheap: a few operations and no allocation after the histogram exists. One thread records at a time.

## How it is tested

The test compiles a program that includes your `bus.hpp`:

```
g++ -std=c++20 -O2 -pthread -static -Wall -I <your folder> <file>.cpp -o <exe> -lws2_32
```

It records known values, such as the ten above, small and large, in different orders and in large numbers, and compares your percentiles with the exact ones. It records 40 million values and checks that memory does not grow. It also uses `now_ns()`, so it checks that the clock never goes backward and counts real nanoseconds.

## Check it by hand

Record the ten values from "The problem" and work out p50, p90 and p99 on paper using the rank rule. Then record 1,234,567 and check that your answer is within 1 percent and not above the recorded maximum. Failures in the test show the values recorded, the `p` asked and both answers.

## Common mistakes

- Taking the rank as `p / 100 * count` rounded down. For p99 of 10 values that gives 9 and the answer 900 instead of 40000.
- A rank of 0 for `p = 0`. The rank must be at least 1.
- Reporting a bucket's low edge, so that an answer is below a recorded value.
- Reporting a bucket edge past the real maximum. Clamp to the smallest and largest recorded values.
- A large local array, which overflows the stack.
- Using `system_clock`, which can jump.

## How real systems do it

HdrHistogram, which this stage is modelled on, counts values into buckets so that memory is fixed and the precision is chosen up front. Load-testing tools often report latency percentiles from a histogram like this rather than from averages, for the reason above. The known trap is coordinated omission: a load generator that waits for each reply before it sends the next request leaves out the time that its slow requests should have waited, so the histogram looks better than users saw. HdrHistogram documents a correction for it. The trade-off of any histogram is precision against memory, and the course picks 1 percent.

## Explain it back

Why is the average a bad way to describe the slow messages? Why does a histogram use the same memory for a billion samples as for ten? What does a result of 200 ns mean on a clock that moves in steps of 100 ns? If a load tool waits for each reply before it sends the next request, which slow periods could its histogram leave out, and why?
