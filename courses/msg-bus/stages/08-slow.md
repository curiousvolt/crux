## What you are building

Your `Bus` from stage 7 has a hidden problem. A subscriber that reads too slowly fills its ring. What should `publish` do then? In this stage you decide, and you build the answer: the publisher never waits. If one subscriber's ring is full, that subscriber loses the message, a counter notes it, and everyone else carries on as if nothing happened.

## The idea

There are three things `publish` can do when a ring is full.

1. **Wait** until there is room. Every subscriber is now only as fast as the slowest one. One stuck reader freezes the publisher and so every other reader. This is what the Broadcast of stage 6 does, and it is right when no message may be lost.
2. **Grow** the ring. A reader that has stopped reading then eats all the memory. The same trouble returns in stage 11.
3. **Drop**: skip that one message for that one subscriber. The publisher keeps its speed, and fast subscribers lose nothing.

The bus chooses 3, which suits a live feed: a screen that shows an old price is worse than a screen that skips a price. The cost is that the slow subscriber has a hole in its stream. It must be able to find out, so each subscriber gets a counter of dropped messages, `dropped()`.

Here is a real run. A bus with a ring of 1024 bytes and one subscriber that does not read. A message of 100 bytes takes 104 bytes with its length, so 9 messages fit (936 bytes). The tenth needs 104 and only 88 are left. After 12 publishes, 9 reached the subscriber and `dropped()` was 3. The subscriber then read 9 messages, all 100 bytes. A new publish after that reached 1 subscriber again.

A bigger run: one publisher sends 1,000,000 messages of 100 bytes, as fast as it can, to two subscribers with a 64 KiB ring each. One subscriber never reads. The other reads in its own thread. The publisher finished in about 119 ms, or 8 million messages per second. The silent subscriber dropped 999,370 messages, and the other received 962,332 and dropped 37,668. The last number is the surprise: even a subscriber that reads all the time can drop, if the publisher goes faster than it can read. Dropping is not only a punishment for stuck readers. It happens whenever the ring is full for a moment.

Details that make this correct:

- **The check comes before the write.** The publisher computes if the whole message (4 bytes of length plus payload) fits, using the reader's `head`. If not, it writes nothing at all. Never write half a message and then notice there is no room. The reader must never see a partial message.
- **A drop is per subscriber.** Each subscriber has its own ring and its own check. A message can reach 2 of 3 subscribers.
- **The return value counts only those who got it.** If 3 subscribers want the topic and one was full, `publish` returns 2.
- **The counter is read by another thread.** The publisher adds to it, and the subscriber's thread or the test's main thread reads it. Use `std::atomic<std::uint64_t>` and `fetch_add(1, std::memory_order_relaxed)`. A plain integer is a data race (stage 2).
- **A message that can never fit** (bigger than the whole ring) is dropped every time and counted like any other drop.

Later messages may fit when an earlier one did not (a small one after a big one). That is allowed. What the subscriber receives is always complete and in order. Order means that for any two messages it got, the one published first comes first.

## Your task

Extend `Bus` from stage 7:

```cpp
std::uint64_t Subscriber::dropped() const;
```

1. `Bus::publish` never waits and never blocks. It does not spin on a full ring.
2. If a subscriber's ring has no room for a message, that subscriber skips the message and its `dropped()` goes up by one. The message does not count in the return value of `publish`.
3. Other subscribers of the same topic are not affected: they still get the message if they have room.
4. Messages a subscriber does receive are complete and in publish order.
5. `dropped()` is 0 at the start and only goes up. It counts each skipped message once.
6. Invalid topic or oversized payload: `publish` still returns 0 and sends nothing, and nobody's `dropped()` changes. Only a message that was valid, and went to the subscriber's topic, can be dropped.

## How it is tested

The test compiles its own program that includes your `bus.hpp`:

```
g++ -std=c++20 -O2 -pthread -static -Wall -I <your folder> <file>.cpp -o <exe> -lws2_32
```

Expect it to make a subscriber that does not read, and others that do, and to publish more than the silent ring can hold. It checks that `publish` does not wait, that `dropped()` rises for the silent subscriber, and that the subscribers that kept up got complete messages in order. A failure names the subscriber and shows the counts.

A wait loop in `publish` shows up as a timeout. Timing depends on the machine.

## Common mistakes

- Writing the length and then finding the payload does not fit. The reader now sees a length with no payload.
- A loop in `publish` that retries the push until it works. That is waiting.
- Counting a drop twice, once in the ring and once in `publish`.
- Counting a skipped message in the return value.
- A plain `std::uint64_t dropped`. It may work today and be a race.
- Letting a full ring of one subscriber cancel the message for the others, for example by returning from the loop early.

## Explain it back

Why is dropping better than waiting for a bus that serves a price screen, and worse for a bus that carries bank transfers? Why must the room check come before the write? Why can a fast subscriber still show dropped messages?
