## What you are building

So far a message goes to one reader. A bus often needs the opposite: one publisher and several subscribers, and every subscriber must see every message, in order. A price feed is the usual example: the screen, the logger and the trading logic all want every price. In this stage you write `Broadcast`, a queue with one writer and up to 16 readers, each reading all items.

## The problem

Two simple designs fail. One ring per subscriber means the publisher writes each message 16 times, and a different ring may be full for each subscriber. One shared ring where each subscriber pops is wrong too: a pop removes the item, so a message reaches only one of them.

The better idea comes from the LMAX Disruptor, a design from a trading firm (the paper is in the reading list). There is one ring, and items are never removed by readers. Instead, every party has a counter:

- The publisher owns one counter: how many items it has written. Item number `k` lives in slot `k & (N-1)`, as in stage 1.
- Each subscriber owns one counter of its own: how many items it has read.

## Invariants to design around

- A subscriber may read item `k` only after the publisher has published it. The subscriber must see the slot's contents before it moves on. Which memory order makes that true on both sides?
- The publisher may write into a slot only when every subscriber has finished with the item that was in that slot one lap earlier. How does the publisher find the slowest subscriber? What does "full" mean in terms of the publisher's counter and that slowest counter?
- Scanning all subscriber counters on every publish is slow. What can the publisher keep between calls, and when is a rescan needed?
- Subscribers must each copy an item, not move it out, because other subscribers read the same slot. Why?
- Each subscriber's counter is written by one thread and read by the publisher. Which cache-line rule from stage 3 applies, and what does it mean for where the counters live?

A worked example to check your rules, with `N = 4` and two subscribers: the publisher writes 4 items, subscriber 1 reads all 4, subscriber 2 reads 1. Can the publisher write item 4 into slot 0? What if subscriber 2 has read nothing?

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

`Cursor` is a nested class. It is returned by value, so it must be movable. Keep it light. Its consumed counter, which the publisher reads, must live inside the `Broadcast`, in an array of 16 aligned slots, because a `Cursor` can be moved around.

1. Up to 16 subscribers. What happens to a 17th is your choice. Throwing `std::length_error` is one good choice. Whatever you do, never write outside your array of 16.
2. Subscribers are created before publishing starts, so a new subscriber starts at position 0.
3. With no subscribers, `try_publish` always succeeds, since nobody holds a slot back.
4. Every subscriber sees every message, in publish order, none lost or repeated.
5. `N` is a power of two from 2 to 2^20 (`static_assert`).
6. Do not move or copy the `Broadcast` after you subscribe. The cursors point into it.
7. The published counter and each subscriber's counter must each sit on a 64-byte cache line of their own. The test checks this on the class.

## How it is tested

The test compiles its own program with your `bus.hpp`:

```
g++ -std=c++20 -O2 -pthread -static -Wall -I <your folder> <file>.cpp -o <exe> -lws2_32
```

It checks the alignment first. It subscribes up to 16 cursors, gives each one its own thread, publishes a stream of numbers from one thread and checks that each subscriber saw exactly that stream. It also checks the full case: when the slowest subscriber is `N` messages behind, `try_publish` must return `false`, and it must work again once that subscriber reads. The test's waiting loops call `std::this_thread::yield()`, because more spinning threads than cores makes everything slow.

## Common mistakes

- Moving an item out of the slot. The next subscriber then reads an empty one.
- Letting the publisher check only one subscriber instead of the slowest of all of them.
- Reading the subscriber count without the right memory order, and so missing a subscriber that just joined.
- Keeping a subscriber's consumed counter in a place the publisher cannot see. The publisher needs the shared one.
- Packing all the consumed counters in a row without padding. It still works, but the subscribers slow each other down.
- A `Cursor` that stores an atomic by value. Atomics cannot be copied or moved.

One honest limit: a subscriber that stops reading stops the publisher once `N` messages are queued. That is the right behavior for some uses and wrong for others. Stage 8 handles slow readers in another way.

## How real systems do it

The LMAX Disruptor (section 3, the design of the Disruptor) uses one ring with a sequence counter per consumer, and the producer waits for the slowest consumer before it reuses a slot. This is the same idea as this stage. The trade-off is that the slowest reader sets the pace for everyone, which is good when no message may be lost and bad when a live feed must keep moving. Later stages show two other answers: drop messages for a slow reader, or cut that reader off.

## Explain it back

Why is one shared ring better than one ring per subscriber? What does the publisher compare to decide the ring is full, and where does it keep the answer between calls? Why must subscribers copy and not move the item? In the Disruptor design, what happens to the whole system when one consumer is slow, and why is that a choice rather than a bug?
