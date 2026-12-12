## What you are building

Real messages are not all the same size, and subscribers do not want all of them. A price tick is a few bytes, a snapshot is thousands, and a reader of the topic `prices.eur` does not want `orders.new`. In this stage you build `Bus`: messages are byte strings sent to a **topic**, which is a name, and each subscriber hears only the topics it asked for.

## The idea

`Ring<T, N>` holds items of one fixed type and size. To carry messages of any size you could use `Ring<std::string, N>`, but a `std::string` allocates memory when it is longer than a few bytes, which brings back the unpredictable cost of stage 1. A better design is a ring of **bytes**. Each message is stored as a 4-byte length followed by the payload:

```
[len][payload][len][payload] ...
```

You already know the machinery. The counters `head` and `tail` now count bytes, not items, and never wrap. A message of `n` bytes needs `4 + n` bytes of room. There is room when `size - (tail - head) >= 4 + n`. The producer copies the length and the payload in, then publishes with one release store of `tail + 4 + n`, so the reader never sees half a message. The reader reads the 4-byte length, then that many bytes, then does a release store of the new `head`.

A message that crosses the end of the array must wrap. A worked example with a ring of 16 bytes, where `tail` is 14 (position `14 & 15 = 14`) and a 4-byte length is to be written: only 2 bytes remain before the end, so you copy 2 bytes at the end of the array and 2 at the start. The standard call is `std::memcpy(dest, src, count)`. Do it in two pieces, for both the length and the payload, on write and on read. Readers copy the bytes into a `std::string`.

The byte ring is an SPSC ring as before, with the same trick of cached copies of the other side's counter and the same cache line padding. Its size is rounded up to a power of two with `std::bit_ceil(n)` from `<bit>`, so the mask works.

Topics. A subscriber gets its own byte ring, and `Bus` keeps a map from topic name to the list of rings that want it. `std::unordered_map<std::string, std::vector<...>>` is enough. Since the publisher is a single thread and subscribing is done before publishing starts, nobody changes the map while it is being read, so no lock is needed. `publish` looks up the topic and pushes the payload into every ring in the list. This is a **fan-out**: one message becomes many copies, one per subscriber.

Two cautions.

- `std::string_view` is a pointer and a length, with no copy. It does not own the characters, so never keep one past the call it came in with.
- If a `Bus` keeps its rings in a `std::vector` and the vector grows, the rings move, and the pointers given to subscribers point at nothing. Keep each ring on the heap, for example in a `std::unique_ptr`.

Some numbers from this machine: one publisher thread, one subscriber thread, ring of 1 MiB, 3 million messages, best of 3:

| Payload (bytes) | 16 | 64 | 256 | 1024 | 4096 |
|---|---|---|---|---|---|
| Million messages per second | 15.8 | 13.3 | 10.3 | 6.9 | 3.2 |
| Megabytes per second | 253 | 851 | 2,624 | 7,056 | 13,140 |

Small messages are limited by per-message work, big ones by copying. Yours will differ.

## Your task

In `bus.hpp`, in `namespace bus`:

```cpp
class Bus {
public:
    class Subscriber { public: bool try_receive(std::string& out); /* stage 8 adds dropped() */ };
    explicit Bus(std::size_t bytes);
    Subscriber subscribe(std::string_view topic);
    std::size_t publish(std::string_view topic, std::string_view payload);
};
using Subscriber = Bus::Subscriber;  // the tests write bus::Subscriber
```

1. `Bus(bytes)`: every subscriber gets a byte ring of `bytes`, rounded up to a power of two. It must be big enough for a message you want to carry: one message takes `4 + payload size` bytes.
2. A **topic** is 1 to 64 characters from `A-Z a-z 0-9 _ . -`. Matching is exact, and case matters.
3. A **payload** is 0 to 65,536 bytes. It may contain zero bytes. An empty payload is a valid message, and the subscriber receives an empty string.
4. `publish` returns the number of subscribers it reached. If the topic is invalid or the payload is longer than 65,536 bytes, it returns 0 and sends nothing. A valid topic with no subscribers also returns 0.
5. `try_receive(out)` puts the next message in `out` and returns `true`, or returns `false` if there is none. It never waits.
6. Messages arrive in the order they were published, complete and unchanged, whatever their size.
7. One thread publishes. Each subscriber is read by its own thread. All `subscribe` calls happen before publishing starts.
8. `Subscriber` is returned by value and must be movable.
9. `subscribe` with an invalid topic still returns a `Subscriber`, but that subscriber never receives anything, not even when someone publishes on the same invalid topic.

## How it is tested

The test compiles its own program that includes your `bus.hpp`:

```
g++ -std=c++20 -O2 -pthread -static -Wall -I <your folder> <file>.cpp -o <exe> -lws2_32
```

It subscribes to several topics, publishes messages of many sizes (including 0 bytes, 65,536 bytes, and sizes that make a message wrap past the end of the ring), reads them in other threads and compares every byte. It also subscribes and publishes to bad topics and sends oversized payloads, and checks the return value is 0 and that nothing arrives. Failure messages say which topic and size, and what came back.

## Common mistakes

- Writing the length and the payload as two separate publishes. A reader may see the length with no payload yet. Publish `tail` once.
- Copying across the end of the array in one `memcpy`. Split it in two.
- A ring size that is not a power of two.
- Counting `publish` as 1 when it reached 3 subscribers. It returns the number of subscribers reached.

## Explain it back

Why does a message need its length stored in front of it? How does a message that wraps get written and read? Why is no lock needed around the topic map?
