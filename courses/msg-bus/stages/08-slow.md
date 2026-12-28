## What you are building

Your `Bus` from stage 7 has a hidden problem. A subscriber that reads too slowly fills its ring. What should `publish` do then? In this stage you decide, and you build the answer: the publisher never waits. If one subscriber's ring is full, that subscriber loses the message, a counter records it, and everyone else carries on as if nothing happened.

## The problem

There are three things `publish` can do when a ring is full.

1. **Wait** until there is room. Every subscriber is then only as fast as the slowest one. One stuck reader freezes the publisher and so every other reader. This is what the Broadcast of stage 6 does, and it is right when no message may be lost.
2. **Grow** the ring. A reader that has stopped reading then eats all the memory. The same trouble returns in stage 11.
3. **Drop**: skip that one message for that one subscriber. The publisher keeps its speed, and fast subscribers lose nothing.

The bus must choose 3 for this stage. The cost is that a slow subscriber has a hole in its stream, so it must be able to find out. Each subscriber gets a counter of dropped messages, `dropped()`.

Think about which choice suits a live price screen and which suits bank transfers. Then check the numbers yourself. A bus with a ring of 1024 bytes and one subscriber that never reads: how many messages of 100 bytes fit? Each message also takes 4 bytes for its length. Work it out before you run the test.

Some things to notice from real runs of the finished bus. One publisher sending 1,000,000 messages of 100 bytes to two subscribers with a 64 KiB ring each, where one never reads, finished quickly, and the silent subscriber dropped 999,370 messages. The subscriber that read all the time still dropped 37,668, because the publisher was faster than it for a moment. Dropping is not only a punishment for stuck readers. It happens whenever a ring is full for a moment.

## Questions that lead to the design

- The publisher must know whether the whole message fits before it writes anything. Using which counter? What goes wrong if you write the length and then find that the payload does not fit?
- Each subscriber has its own ring and its own check. What does that mean when a message reaches two of three subscribers?
- What should `publish` return when one of three subscribers had no room? Should the message count toward the return value?
- The publisher adds to the drop counter, but the subscriber's thread or the test's main thread reads it. Which kind of variable is safe for that, and which memory order is enough for a counter?
- A message bigger than the whole ring can never fit. What should happen to it, and does your check handle it without a special case?

## Your task

Extend `Bus` from stage 7:

```cpp
std::uint64_t Subscriber::dropped() const;
```

1. `Bus::publish` never waits and never blocks. It does not spin on a full ring.
2. If a subscriber's ring has no room for a message, that subscriber skips the message and its `dropped()` goes up by one. The message does not count in the return value of `publish`.
3. Other subscribers of the same topic are not affected: they still get the message if they have room.
4. Messages a subscriber does receive are complete and in publish order. Later messages may fit when an earlier one did not, and that is allowed.
5. `dropped()` is 0 at the start and only goes up. It counts each skipped message once.
6. Invalid topic or oversized payload: `publish` still returns 0 and sends nothing, and nobody's `dropped()` changes. Only a valid message on the subscriber's topic can be dropped.

## How it is tested

The test compiles its own program that includes your `bus.hpp`:

```
g++ -std=c++20 -O2 -pthread -static -Wall -I <your folder> <file>.cpp -o <exe> -lws2_32
```

It makes a subscriber that does not read, and others that do, and publishes more than the silent ring can hold. It checks that `publish` does not wait, that `dropped()` rises for the silent subscriber, and that the subscribers that kept up got complete messages in order. A failure names the subscriber and shows the counts. A wait loop in `publish` shows up as a timeout. Timing depends on the machine.

## Common mistakes

- Writing the length and then finding the payload does not fit. The reader then sees a length with no payload.
- A loop in `publish` that retries the push until it works. That is waiting.
- Counting a drop twice, once in the ring and once in `publish`.
- Counting a skipped message in the return value.
- A plain integer for `dropped()`. It may work today and still be a data race.
- Letting a full ring of one subscriber cancel the message for the others, for example by returning from the loop early.

## How real systems do it

Message systems differ in how they treat a slow consumer. ZeroMQ puts a high-water mark on each socket: a limit on how many messages may wait, after which the sender either blocks or drops, depending on the socket type. NATS caps the bytes it buffers for each connection (`max_pending`) and closes a connection whose writes stay blocked past `write_deadline`. Each choice trades a stuck sender or a lost message against memory. The bus here drops per subscriber, which keeps the publisher fast but makes the loss visible through `dropped()`.

## Explain it back

Why is dropping better than waiting for a bus that serves a price screen, and worse for a bus that carries bank transfers? Why must the room check come before the write? Why can a fast subscriber still show dropped messages? Which of the high-water-mark or disconnect choices would you pick for a feed where a slow client must not get stale data, and why?
