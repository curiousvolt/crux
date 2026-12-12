## What you are building

So far a message goes to one reader. A bus often needs the opposite: one publisher and several subscribers, and every subscriber must see every message, in order. A price feed is the usual example: the screen, the logger and the trading logic all want every price. In this stage you write `Broadcast`, a queue with one writer and up to 16 readers, each reading all items.

## The idea

The first attempt is one `Ring` per subscriber. The publisher pushes each message 16 times, once into each ring. That works, but the publisher does 16 times the writing, and a different ring may be full for each subscriber. A second attempt is one shared ring where each subscriber pops. That is wrong: a pop removes the item, so a message goes to only one of them.

The better idea comes from the LMAX Disruptor, a design from a trading firm (the paper is in the reading list). There is one ring. Items are never removed. Instead, there are counters:

- The publisher owns one counter, `published`: how many items it has written. Item number `k` lives in slot `k & (N-1)`, as in stage 1.
- Each subscriber owns one counter of its own, `consumed`: how many items it has read.

Rules of the road:

1. A subscriber may read item `k` only when `published > k`. It loads `published` with acquire, reads the slot, and then stores its own `consumed = k + 1` with release.
2. The publisher may write into slot `k & (N-1)` only when every subscriber has read item `k - N`, the item that is there from the last lap. That means `published - slowest >= N` is "full", where `slowest` is the smallest `consumed` of all subscribers. When it is full, `try_publish` returns `false`.

The publisher is as fast as the slowest reader lets it be. This is the same trick as stage 2, with `published` as `tail` and the smallest `consumed` as `head`.

The slowest-reader scan reads up to 16 counters, which would be slow if the publisher did it on every call. So it keeps a plain copy of the last minimum it saw, as in stage 3, and rescans only when that copy says "full". Each `consumed` counter lives on its own 64-byte cache line (`alignas(64)`), or the subscribers will fight each other for it.

A worked example with `N = 4` and two subscribers, S1 and S2. The publisher writes 4 items: `published = 4`. S1 reads 4, S2 reads 1. `slowest = 1`. Is the next write allowed? `published - slowest = 3`, less than 4, so yes: the slot of item 4 is slot 0, which held item 0, and both have read it. After that write, `published = 5`, and `5 - 1 = 4`, so the next call returns `false` until S2 moves on.

Here is how fast it is. On this machine, with one publisher and subscribers each on their own thread, 2 million messages each, ring of 1024, best of 3 (in million messages per second published; every subscriber still sees every message):

| Subscribers | 1 | 2 | 4 | 8 | 16 |
|---|---|---|---|---|---|
| Million msg/s | 154 | 125 | 78 | 56 | 36 |

It slows down as readers are added, because each one is another core that must fetch the lines the publisher wrote. The machine here has 16 logical cores, so 16 subscribers plus the publisher is already more threads than cores. Your numbers will differ.

## Your task

In `bus.hpp`, in `namespace bus`:

```cpp
template <class T, std::size_t N> class Broadcast
```

| Member | Rule |
|---|---|
| `Cursor subscribe()` | Returns a new subscriber handle. Called before publishing starts, from any thread, even from different threads at the same time. |
| `bool try_publish(const T&)` | Writes the next item. Returns `false` when the slowest subscriber is `N` messages behind. One publisher thread only. |
| `std::optional<T> Cursor::try_next()` | The next item for this subscriber, in order, or an empty optional if there is none yet. |

`Cursor` is a nested class. It is returned by value, so it must be movable. Keep it light: a pointer to the `Broadcast`, its index, and its own counters. Its `consumed` counter that the publisher reads must live inside the `Broadcast` (in an array of 16 aligned slots), because a `Cursor` can be moved around.

1. Up to 16 subscribers. What happens for a 17th is your choice. Throwing `std::length_error` is a good one. Whatever you do, never write outside your array of 16.
2. A subscriber starts at the current `published`, which is 0 if subscribed before publishing.
3. With no subscribers, `try_publish` always succeeds, since nobody holds a slot back.
4. Every subscriber sees every message, in publish order, none lost or repeated.
5. `N` is a power of two from 2 to 2^20 (`static_assert`). Subscribers copy items out of the slot and do not move them, because the other subscribers read the same slot.
6. Do not move or copy the `Broadcast` after you subscribe. The cursors point into it.

## How it is tested

The test compiles its own program with your `bus.hpp`:

```
g++ -std=c++20 -O2 -pthread -static -Wall -I <your folder> <file>.cpp -o <exe> -lws2_32
```

It subscribes up to 16 cursors, gives each one its own thread, publishes a stream of numbers from one thread and checks that each subscriber saw exactly that stream. Expect it also to check the full case: when the slowest subscriber is `N` messages behind, `try_publish` must return `false`, and it must work again once that subscriber reads. The test's waiting loops call `std::this_thread::yield()`, because more spinning threads than cores makes everything slow. Do the same in your own experiments.

## Common mistakes

- Moving an item out of the slot (`std::move`). The next subscriber then reads an empty one.
- Letting the publisher check only one subscriber instead of the smallest of all of them.
- Reading `subscriber_count` without acquire, and so missing a subscriber that just joined.
- Using a subscriber's own private copy of `consumed` that the publisher cannot see. The publisher needs the shared one.
- Packing all `consumed` counters in a row without padding. It still works, but the subscribers then share cache lines and slow each other down.
- A `Cursor` that stores an atomic by value. Atomics cannot be copied or moved.
- Subscribing after publishing began. In this stage that is not allowed.

One honest limit: a subscriber that stops reading stops the publisher once `N` messages are queued. That is the right behavior for some uses and wrong for others. Stage 8 will handle slow readers in another way.

## Explain it back

Why is one shared ring better than one ring per subscriber? What does the publisher compare to decide the ring is full? Why must subscribers copy and not move the item?
