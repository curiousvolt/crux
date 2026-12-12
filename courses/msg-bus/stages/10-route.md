## What you are building

The broker from stage 9 accepts frames and throws them away. Now it does its job: when a client sends a `P` frame (publish) on a topic, the broker sends an `M` frame (message) to every client that subscribed to that topic. This is the same fan-out as the `Bus` of stage 7, now across processes.

## The idea

The broker needs two pieces of memory.

- For each client: the set of topics it subscribed to.
- For each topic: the list of clients subscribed to it.

Both are needed. Publishing uses the second one: find the topic, visit its clients. Closing a client uses the first: for each topic the client had, take the client out of that topic's list. If you forget this, the broker later sends to a socket that no longer exists, or to memory that was freed.

A small design: each client is an object held by `std::unique_ptr`, so its address never changes. The topic lists hold raw pointers to them, in a `std::unordered_map<std::string, std::vector<Client*>>`. A `std::unordered_set<std::string>` per client tells you if it already subscribed.

The handling of each frame, now with effect:

- `S topic`: if the client is not yet subscribed to the topic, add it to both structures. A second `S` for the same topic changes nothing. The client must not get each message twice.
- `U topic`: remove it from both. An `U` for a topic it was not subscribed to is harmless.
- `P topic 0 payload`: build one `M` frame with the same topic, a zero byte and the same payload, using the layout of stage 9 (4-byte little-endian length, kind `M`, topic, 0, payload). Build it once. Append a copy to the output buffer of each subscribed client. That includes the sender, if it subscribed to the topic. A publish to a topic with no subscribers is dropped.
- A client that closes (`recv` returns 0 or an error) is removed everywhere, and its socket is closed.

**Order.** Messages from one publisher reach each subscriber in the order the broker received them from that publisher. Since the broker handles one frame at a time and appends to the output buffers in that order, this comes for free. Messages from two different publishers may be interleaved in any order.

**Sending.** Each client gets an **outbox**, which is a `std::string` of bytes waiting to go out, plus a count of how many were already sent. After routing, try to send the outbox with `send`. On a non-blocking socket `send` may take only part of the bytes, or none (`WSAEWOULDBLOCK`). The rest stays in the outbox for the next try. When the outbox is empty, reset it. A message with a 64 KiB payload is bigger than what a socket may take in one call, so you need this even when every client is healthy. Stage 11 builds on exactly this outbox, so write it carefully now.

One more danger: while you walk the subscribers of a topic to append the frame, do not remove a client from that list. Mark a client as dead and remove dead clients after the loop.

For scale, here are two measurements of a finished broker on this machine, made with a small test client. First, one publisher sent 300,000 messages with 64 payload bytes in batches to one subscriber. It took 0.09 seconds, about 3.2 million messages per second through the broker. Second, a client sent one message to the broker and waited for it to come straight back to itself (a round trip over loopback TCP, with `TCP_NODELAY` set). The median was 101 microseconds, p99 was 181 microseconds and the maximum was 787 microseconds. That is about 500 times the 200 ns median of a round trip between two threads of one program (stage 12). Crossing a process boundary through the kernel costs far more than touching shared memory. `TCP_NODELAY` is a socket option that stops the operating system from holding back small writes to merge them. Your numbers will differ.

## Your task

Extend `serve PORT`:

1. `P` sends an `M` frame to every client subscribed to the topic, including the sender if it is subscribed. The `M` frame has the same topic and payload as the `P` frame.
2. For each publisher, messages are delivered in the order the broker received them.
3. `S` twice for the same topic equals `S` once. `U` stops delivery. A client gets each message exactly once.
4. A client that disconnects is removed from every topic. The broker keeps running.
5. Everything from stage 9 still works: framing, errors, 64 clients, `X`, closing on standard input end.

## How it is tested

The test compiles `main.cpp` in your folder (and only that file; put other code in headers) and runs the program:

```
g++ -std=c++20 -O2 -pthread -static -Wall -I <your folder> main.cpp -o .build/bus.exe -lws2_32
```

It starts the broker, waits for `READY` and connects several clients. They subscribe, unsubscribe, publish and read, and the test compares the `M` frames it receives with what it expects, including order, duplicate subscriptions, the sender hearing itself, and clients that quit in the middle. Tests of earlier stages run again first, so keep stage 9 working. 

## Common mistakes

- Sending only to others. The sender must get its own message if it is subscribed.
- Adding a client to the topic list twice on a repeated `S`.
- Leaving a closed client in a topic list, then sending to freed memory.
- Removing a client from a list while looping over it.
- Building the `M` frame in a different layout from `P`: the body must be `topic`, a zero byte, `payload`.
- Calling `send` once and forgetting the bytes it did not take.

## Explain it back

Why does the broker keep topics for each client and clients for each topic? What stops a client getting a message twice? Why does the order of messages from one publisher survive in a single-threaded broker?
