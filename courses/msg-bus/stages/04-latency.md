## The situation

Your bus will serve 2,000 topics, and somebody has to see how long messages wait on each of them. So every topic gets a **histogram**: an object that takes in waiting times in nanoseconds and can say how long the slowest one percent waited. A quiet topic gives it ten thousand times that are close together. A wild one gives it a million, from a microsecond to 18 minutes.

- **Memory.** All 2,000 together get 64 MB. That is **32 KB** for one.
- **Precision.** After each release the team compares two answers, and a change of 5 percent must show. Both answers can be wrong, so each may be off by at most **2.5 percent**.
- **The hot path.** Times are recorded while messages move. Asking the system for memory can take long at a bad moment, so at most one record in 10,000 may do it: **100 calls** in a million.

## The idea

Say ten messages took these times: 100, 200, 200, 300, 300, 300, 400, 500, 900 and 40,000. The average is 4,320, and not one message took about that long. So report **percentiles**. The p-th percentile is the smallest recorded value `v` such that at least p percent of all values are `v` or less. Here p50 is 300, p90 is 900 and p99 is 40,000.

To find it, take the **rank** `ceil(p / 100 * count)`, but at least 1. In sorted order, the value at that rank is the answer.

Sorting needs every value. A histogram keeps less: it cuts the range into **buckets** and counts how many values fell into each. To answer, it adds up the counts until it reaches the rank. It then knows the bucket, but not where in the bucket the value was. The width of a bucket is your error, and the number of buckets is your memory.

## The decision

Which buckets do you keep, and when do you make them?

- **A fixed table.** Cut the whole range from 1 to 2^40 into buckets before the first value comes. Every topic pays for buckets that it never uses, and recording never asks for memory.
- **A table that grows.** Keep only the buckets between the smallest and the largest value so far, and make it longer when a value falls outside. A quiet topic stays small. Growing asks for memory, and for a moment the old table and the new one exist together.

There is a second choice in both: where the edges go. You can cut each power of two into equal parts, which needs a few bit operations. Or you can make every bucket the same percentage wide, which needs fewer buckets but a logarithm for each record. The test does not measure that time.

**Shortcuts that fail:** keeping every value; one counter for each power of two; an exact counter for each value up to a million; and a random sample of a few thousand values, sorted when somebody asks.

## The floor

The material is bytes. Work it out in three steps for the wild topic: a million values, from 1,000 to 2^40.

1. **How many buckets?** An answer `a` is good for every value that it misses by at most 2.5 percent. What are the smallest and the largest of these values? How many such steps, one after the other, lead from 1,000 to 2^40?
2. **How many bits for each count?** Spread the million values evenly over your buckets. How many bits does one count need, if it can be anything from 0 to its share?
3. **Multiply,** and turn bits into bytes.

No design can use less, because all these different counts must give different answers. Do the same for the quiet topic: 10,000 values from 200 to 2,000.

Now predict your own design: its bytes for both topics, and its largest error.

## The limits

| Cost | Limit | Who needs it |
|---|---|---|
| Memory at its largest, quiet and wild topic | 32 KB (32,768 bytes) | the machine, which has 64 MB for 2,000 topics |
| Largest error, quiet and wild topic | 2.5 percent | the team that looks for a change of 5 percent |
| Heap calls while a million values are recorded | 100 | the messages that wait behind a slow call |

**Question the requirement.** Suppose the team only ever looks at p99 and above. Which of your buckets could then be wide, and which limit would you ask to change?

## Your task

In `bus.hpp`, in `namespace bus`:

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

1. `count()`, `min()` and `max()` are exact. With nothing recorded, they and `percentile(p)` return 0.
2. `percentile(p)` uses the rank from "The idea". Its answer may miss the true value by the width of your buckets, but it always lies between `min()` and `max()`, and it never goes down when `p` goes up.
3. Values go from 0 to 2^40. One thread records at a time.
4. Take memory with `new`, or with containers such as `std::vector`, because that is what the test counts. A large local array overflows the stack.
5. `now_ns()` uses `std::chrono::steady_clock`, which only goes forward. `system_clock` can jump when somebody sets the time.

A clock has steps. On the author's Windows machine this one moved by 100 ns at a time, so a result of 200 means "between 100 and 300".

## How it is tested

The test compiles a small program that includes your `bus.hpp`:

```
g++ -std=c++20 -O2 -pthread -static -Wall -I <your folder> <file>.cpp -o <exe> -lws2_32
```

First it checks the ranks, with values so far apart that a wrong rank cannot look like a small error. Then it records the two topics. It counts the bytes of the object and all it takes with `new`, compares your answers with the sorted values at every eighth of a percent and at p99.9 and p99.99, and keeps the largest error.

It does not see memory taken with `malloc`, and it does not measure how long one `record` takes.

## Measure it, then break it

Run the tests and compare the numbers with your prediction. Which part of the gap to the floor comes from empty buckets, and which from counters that are wider than they need to be?

Then build the other kind of table and run again. The record needs the costs of both.

**Delete.** Your counters probably have 64 bits. Make them half as wide. At 10,000 messages a second, after how many days does one overflow, and what would your histogram say then?

**Break it.** Record the quiet topic, and then a single value of 2^40. What does each of your designs hold before and after? Now think of a machine on which every topic has one such moment a day.

## How real systems decide

- **HdrHistogram** fixes range and precision at the start. Its memory is constant, and recording never allocates. Following values up to 3.6 billion with 3 significant digits takes about 185 KB ([README](https://github.com/HdrHistogram/HdrHistogram)). That is more exact than you need, and too large for this machine.
- **DDSketch**, from Datadog, promises a relative error and lets its table grow with the range. A variant has a largest number of buckets and merges the lowest ones when it runs out ([README](https://github.com/DataDog/sketches-go), [the store](https://github.com/DataDog/sketches-go/blob/master/ddsketch/store/collapsing_lowest_dense_store.go)).
- **Prometheus** stores only the buckets that are in use, so that empty ones cost nearly nothing ([native histograms](https://github.com/prometheus/docs/blob/main/docs/specs/native_histograms.md)).

## Common mistakes

- Rounding the rank down. For p99 of ten values that gives rank 9, and the answer 900.
- A rank of 0 for `p = 0`.
- Answering with an edge of the bucket. Which place in the bucket is closest to all of its values?
- An answer above the largest value recorded.
- Letting a value of 0 reach a logarithm.

## Explain it back

1. How many times the floor did each design cost, on the quiet topic and on the wild one? Where do the extra bytes go?
2. Why does a sample of 3,000 values answer well for one topic and badly for the other?
3. You get 200,000 topics, and nearly all of them are quiet. Which design do you want, and which limit do you meet first?
4. Why must the error be a percentage of the value, and not a number of nanoseconds?
