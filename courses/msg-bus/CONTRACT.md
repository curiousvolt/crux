# Low-latency message bus course: contract

Platform rules are in the root `CONTRACT.md` (sections 2 and 4 to 9). This file replaces its section 3 for this course.

**What the learner ends with:** a C++ message bus. In one process: lock-free queues between threads, measured in nanoseconds. Across processes: a TCP broker that routes messages by topic and is never slowed down by a slow client.

**Reader:** knows basic C++ (classes, templates, `std::vector`, references) and has written a little multithreaded code or none. Has not used atomics or sockets.

**Tools:** C++20, standard library, plus Winsock (`ws2_32`) for part 2. Compiler: g++ (MSYS2 UCRT64). No other libraries.

## How code is built and tested

The learner's folder holds `bus.hpp` (stages 1 to 8) and `main.cpp` (stages 9 to 12), plus any other headers they like. `crux.json` is `{"course": "msg-bus", "run": [".build/bus.exe"]}`.

Tests compile the code themselves, with:

`g++ -std=c++20 -O2 -pthread -static -Wall -I <solution> <file>.cpp -o <exe> -lws2_32`

- Stages 1 to 8: the test writes its own `harness.cpp` that does `#include "bus.hpp"`, compiles it in a temporary folder, runs it, and reads its output. The test never shows the learner the harness source, but every failure says what was called, with what, what was expected and what came back.
- Stages 9 to 12: the test compiles `<solution>/main.cpp` (other `.cpp` files are not compiled; put code in headers) to `<solution>/.build/bus.exe` and runs it.
- A compile error is a normal failure. The message shows the first 40 lines of compiler output. Warnings are not failures.
- Each test may compile once per run (two compiles at most), because g++ takes several seconds. The compiler is found on `PATH`, else in `C:\msys64\ucrt64\bin`. If neither has `g++`, it is a tester fault with a message saying how to install it.
- Stages 10 and 11 compile `main.cpp` a second time, into the test's own folder, together with `COUNT_NET` from `tests/kit.py`. It replaces `operator new` and `delete`, and defines the import pointers `__imp_send`, `__imp_recv`, `__imp_select` and `__imp_WSASend`, so it counts bytes and calls without changing the learner's code. It can also make the sockets of chosen clients look full. Memory from `malloc` is not counted. Stages 4 and 8 count in the harness.

Everything is in `namespace bus`. Types used by tests are given exactly below; learners may add members.

## Part 1: in one process (`bus.hpp`)

| # | id | Adds | Rules |
|---|---|---|---|
| 1 | `ring` | `template <class T, std::size_t N> class Ring` | Bounded FIFO. `N` is a power of two, 2 to 2^20 (else `static_assert`). `bool try_push(const T&)` false when full; `std::optional<T> try_pop()` empty when empty; `std::size_t size() const`; `static constexpr std::size_t capacity() { return N; }` holds exactly N items. One thread only in this stage. Allocation-free after construction. |
| 2 | `spsc` | Same `Ring`, now safe for one producer thread and one consumer thread at the same time | Indices are `std::atomic<std::size_t>`, with release on publish and acquire on read. Test: 20 million items through, in order, none lost or repeated, several runs, each within a time limit (a non-atomic version usually hangs or loses items at `-O2`). `size()` may be approximate while both threads run, but it errs on the safe side: when the producer sees `size() < N`, its next `try_push` succeeds, and when the consumer sees `size() > 0`, its next `try_pop` gives an item. A test waits by calling `size()` in a loop (a plain-integer index then usually hangs, because the compiler reads it only once). |
| 3 | `fast` | Speed, against a real queue | With one producer and one consumer thread pinned to two physical cores, compared in the same program with `rigtorp::SPSCQueue<std::uint64_t>(1024)` (downloaded from GitHub at a pinned commit, SHA-256 checked): over 5 pairs of runs, alternating who goes first, the median of yours/rigtorp's items per second is at least 0.5 and the median of yours/rigtorp's median round trip (two rings, one each way, cycle-counter timing) is at most 1.5. The lesson teaches rigtorp's layout: each published index alone in a 128-byte block, each thread's private copy of its own index and cached copy of the other's in a block of their own. |
| 4 | `latency` | `class Histogram` (**decision**) | `void record(std::uint64_t ns)`; `std::uint64_t count() const`; `std::uint64_t percentile(double p) const` for p in [0, 100]: the smallest recorded value v such that at least p percent of values are <= v (p = 0 gives the minimum), missed by at most the width of a bucket, always between `min()` and `max()`, and never lower for a higher p; `max()`, `min()` and `count()` are exact; 0 for all when empty. Values 0 to 2^40. How the counts are stored is the learner's choice. Limits, for 10,000 values from 200 to 2,000 and for 1,000,000 values from 1,000 to 2^40: at most 32,768 bytes at the largest moment (the object plus what it takes with `new`), a largest error of 2.5 percent (at every eighth of a percent, p99.9 and p99.99), and 100 calls to `new` while the million values are recorded. Also `std::uint64_t now_ns()`: a steady clock in nanoseconds. |
| 5 | `mpsc` | `template <class T, std::size_t N> class MpscQueue` | Same methods as `Ring`; any number of threads may `try_push` at once, one thread pops. No mutex (checked in the source). Speed, against a real queue: with 4 producer threads and one consumer, each pinned to its own core, over 5 pairs of runs against `rigtorp::MPMCQueue<std::uint64_t>(1024)` (downloaded from GitHub at a pinned commit, SHA-256 checked), alternating who goes first, the median of yours/rigtorp's items per second is at least 0.5. Each producer's items come out in that producer's order; nothing is lost or repeated. |
| 6 | `broadcast` | `template <class T, std::size_t N> class Broadcast` | One publisher, up to 16 subscribers, every subscriber sees every message in order. `Cursor subscribe()` (before publishing starts, from any thread); `bool try_publish(const T&)` false when the slowest subscriber is N messages behind; `std::optional<T> Cursor::try_next()`. Subscribers run on their own threads. Test wait loops call `std::this_thread::yield()`. |
| 7 | `topics` | `class Bus` | Messages are byte strings on named topics. `explicit Bus(std::size_t bytes)` (a byte ring per subscriber of that size, rounded up to a power of two); `Subscriber subscribe(std::string_view topic)` (the type is reachable as `bus::Subscriber`; a subscriber on an invalid topic exists but never receives anything); `std::size_t publish(std::string_view topic, std::string_view payload)` returns how many subscribers it reached; `bool Subscriber::try_receive(std::string& out)`. Topic: 1 to 64 characters `A-Za-z0-9_.-`, exact match only. Payload 0 to 65 536 bytes; larger, or an invalid topic: `publish` returns 0 and nothing is sent. Messages of any size share one byte ring per subscriber with a length in front of each; a message that does not fit at the end wraps (layout is free). Single publisher thread; each subscriber reads on its own thread; subscribing happens before publishing starts. |
| 8 | `slow` | Slow subscribers (**decision**) | `Bus::publish` never waits. While a subscriber's ring has room, nothing is lost for it. When it is full, the learner's rule decides which messages go. Every valid message on the topic is in the end either received or counted by `std::uint64_t Subscriber::dropped() const`, exactly once. `publish` returns the number of subscribers whose ring took the message; losing it later does not change that. A message larger than the ring is lost and not taken. Other subscribers are not affected. Messages a subscriber receives are complete, in order and come once. Costs, on `Bus(65536)` with 56-byte messages: lost while 1,400 are published without a read (at most 700); age of the first message read after 20,000 (at most 2,000 messages); average age when 4 are read for every 5 published (at most 2,000); holes in that run (shown, no limit). |

## Part 2: across processes (`main.cpp`)

`.build/bus.exe serve PORT` starts a broker on 127.0.0.1:PORT (it prints `READY` on standard output, flushed, once it accepts connections) and runs until a client sends a shutdown frame (`X`) or its standard input ends; then it closes all connections and exits with code 0 within 2 seconds.

Wire format, both directions, any number of frames per TCP read and any frame split across reads: a frame is a 4-byte little-endian length L (of what follows, 1 to 1 + 64 + 1 + 65 536), then 1 byte kind, then the body.

| kind | from | body |
|---|---|---|
| `S` (subscribe) | client | topic |
| `U` (unsubscribe) | client | topic |
| `P` (publish) | client | topic, one byte 0, payload |
| `M` (message) | broker | topic, one byte 0, payload |
| `X` (shutdown) | client | empty |
| `E` (error) | broker | text, then the broker closes that connection |

| # | id | Adds |
|---|---|---|
| 9 | `frames` | Broker accepts at least 64 clients at once, reads frames with any splitting, answers a frame with a bad length, unknown kind or invalid topic with `E` and closes that client only. `X` (empty body) stops the broker; `X` with a body gets `E`. Subscribing to an invalid topic gets `E`. Tests keep the broker's standard input open as a pipe. No routing yet: publishes are accepted and dropped. |
| 10 | `route` | Each `P` is sent as `M` to every client subscribed to that topic, including the sender if subscribed, in the order the broker received them from that publisher. `S` twice is the same as once; `U` stops delivery; a closed client is removed. A client gets each message once. **Decision:** how a message waits for many subscribers. Limits, with 50 subscribers that do not read: 8 MB held for 30 messages of 32,000 bytes, 8 MB for 1,000 messages of 24 bytes, and then 50 `send` calls for each subscriber for the 1,000. Calls to `new` for each small message are shown without a limit. |
| 11 | `backpressure` | One thread, non-blocking sockets with `select` (or another way that never blocks on one client). Each client has an outbox. **Decision:** which client is cut off when too much is waiting, and when. A client that is cut off is sent `E` text `slow` (best effort) and closed. A client that stops reading never delays delivery to others. A client that never reads is cut off at some point; one that is less than 1 MB behind while hardly any memory is used is not; one that is not cut off gets everything. Limits: a single silent client survives being 4 MB behind; at most 16 MB held for one silent client, and while 60 clients pause with half a MB each; at most 4 clients cut off when 40 are 208 KB behind and one is 7.5 MB behind. |
| 12 | `measure` | `bus.exe bench` (no broker) runs the stage 3 and 5 queues and a ping-pong between two threads over two `Ring`s, and prints exactly these lines: `spsc_msgs_per_sec N`, `mpsc_msgs_per_sec N`, `pingpong_p50_ns N`, `pingpong_p99_ns N`, `pingpong_max_ns N`, using the stage 4 `Histogram`. The test checks the format, that the numbers are plausible (p50 <= p99 <= max, p50 between 20 ns and 100 000 ns, throughputs above 1 million) and that the broker passes a final round trip test: 8 clients, 2 000 messages, all delivered, in order. Then, against a real broker: nats-server v2.15.3 (pinned GitHub release, SHA-256 checked) and the learner's broker each serve one client that publishes a 64-byte message on a topic it is subscribed to and waits for it, 2000 times, with the same client code; 3 rounds alternating who goes first; the median of the 3 ratios of median round trips is at most 2.0. |

Lessons must say honestly: timings depend on the machine and on what else runs; x86 is forgiving about memory order, so a wrong order may pass these tests and still fail on ARM; the broker is a teaching broker (no authentication, no persistence, one machine, IPv4 loopback).
