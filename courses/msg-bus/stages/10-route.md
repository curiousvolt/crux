## What you are building

The broker from stage 9 accepts frames and throws them away. Now it does its job: when a client sends a `P` frame (publish) on a topic, the broker sends an `M` frame (message) to every client that subscribed to that topic. This is the same fan-out as the `Bus` of stage 7, now across processes.

## The problem

The broker needs two pieces of memory, and each answers a different question:

- For each client: the set of topics it subscribed to. A client that subscribes twice must not get each message twice, and a client that unsubscribes must stop getting them.
- For each topic: the clients subscribed to it. Publishing needs this: find the topic and visit its clients.

Both are needed. When a client closes, you must remove it from every topic it had. If you forget, the broker later sends to a socket that no longer exists, or to memory that was freed.

## Invariants to keep

- A client object must keep the same address while the broker holds pointers to it. How can you guarantee that?
- The two structures must always agree. When one changes, what else must change with it?
- While you walk the subscribers of a topic to add a frame, can you safely remove a client from that list? What should you do with a client that has died during the walk?
- Messages from one publisher must reach each subscriber in the order the broker received them. A single-threaded broker that appends to each client's output in the order it handles frames gives you this. Why, and what would break it?

## Behaviour of each frame

- `S topic`: if the client is not yet subscribed to the topic, add it to both structures. A second `S` for the same topic changes nothing.
- `U topic`: remove it from both. A `U` for a topic it was not subscribed to is harmless.
- `P topic 0 payload`: build one `M` frame with the same topic, a zero byte and the same payload. Use the layout of stage 9: a 4-byte little-endian length, kind `M`, the topic, a zero byte, the payload. The length counts everything after the first four bytes. Give a copy to each subscribed client. That includes the sender, if it subscribed to the topic. A publish to a topic with no subscribers is dropped.
- A client that closes (`recv` returns 0 or an error) is removed everywhere, and its socket is closed.

**Outbox.** Each client needs an outbox: bytes waiting to go out, plus a count of how many were already sent. On a non-blocking socket `send` may take only part of the bytes, or none (`WSAEWOULDBLOCK`). Nothing may be lost, so the rest must stay for the next pass. A 64 KiB payload may not fit in what the socket accepts in one call, so you need this even when every client is healthy. Stage 11 builds on the outbox, so write it carefully now.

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

## Check it by hand

Run a small client that subscribes to a topic twice and publishes once. It must receive exactly one `M` frame, including when it is the publisher. If a client sees nothing, check what happens to an outbox that was only partly sent. If the broker crashes after a client quits, look for a closed client that is still in a topic list.

## Common mistakes

- Sending only to others. The sender must get its own message if it is subscribed.
- Adding a client to a topic list twice on a repeated `S`.
- Leaving a closed client in a topic list, then sending to freed memory.
- Removing a client from a list while looping over it.
- Building the `M` frame in a different layout from `P`.
- Calling `send` once and forgetting the bytes it did not take.

## How real systems do it

NATS routes by subject and matches wildcard subscriptions (`*` and `>`), so it looks up a subject against patterns, not a single exact key. This course uses exact topic names and a plain map, which is enough for the protocol but not for wildcards. Real brokers also keep one outbox per connection, like this stage, because a slow connection must not stop the others. The trade-off is that a flat map is simple and fast for exact names, but matching patterns needs a tree-shaped index, and that index costs more work per publish.

## Explain it back

Why does the broker keep topics for each client and clients for each topic? What stops a client getting a message twice? Why does the order of messages from one publisher survive in a single-threaded broker? If NATS-style wildcards were added, what would the topic lookup have to do for each publish?
