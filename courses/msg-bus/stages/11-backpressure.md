## What you are building

In stage 8 a slow subscriber could not stop the publisher. The network broker must give the same promise. A client can stop reading: its program froze, or its network is slow. The broker holds messages for it, and the pile grows. This stage makes the broker safe: one thread, no call that can block on one client, an upper limit on what is held for each client, and a clean way to cut off a client that falls behind.

## The problem

Suppose the broker uses ordinary blocking sockets and loops over the subscribers calling `send`. The operating system keeps a **send buffer** for each connection, a limited amount of memory for bytes that were sent but not yet taken by the other side. If the client does not read, its buffer fills, and then `send` **blocks**: the call does not return until there is room. The broker thread is stuck, and it serves nobody else. One frozen client freezes everyone.

Avoiding that by keeping every unsent message in memory fails differently. A client that never reads takes more and more memory. Here is a real run: a publisher sends 20,000 messages of 4,096 bytes, which is about 82 MB, to two subscribers, one that reads and one that never does. Without a limit, the broker would hold about 82 MB for the stuck one, and a longer run would hold more.

## Invariants to design around

1. **No call may block on one client.** Which socket setting makes `recv` and `send` return at once? What does `send` return when it cannot take all the bytes, and what does it mean when it takes only some?
2. **Each client has an outbox** of bytes waiting to go out, and the broker remembers how much of the outbox was already sent, so a partly sent frame resumes at the right byte. How can the loop wait until a client's socket has room again, without blocking on that client and without spinning? (The `select` call has a write set for this.)
3. **A limit on what is held.** The outbox may hold at most 1 MiB (1,048,576 bytes) of unsent data. When one more routed message would take a client over that limit, that client is too slow.
4. **Keep the stream well formed.** If you cut a client off, what happens to the frame that is already partly sent? Which frames may you discard, and what must the client receive last?

Some questions about the numbers. Why 1 MiB and not 1 KB or 1 GB? What does the operating system already hold for each client before your outbox starts to fill? What does the stuck client learn when it is cut off, and when?

## Your task

Extend `serve PORT`:

1. One thread runs the broker loop. All sockets are non-blocking. A second thread that only watches standard input is allowed.
2. Each client has an outbox. Frames are sent as the socket accepts them. Use `select`, or another method that never blocks on one client.
3. When a client's unsent bytes would exceed 1 MiB (more than 1,048,576), send it the frame `E` with the text `slow`, as well as you can, and remove it. Other clients are not affected.
4. A client that stops reading never delays delivery to the others. They keep receiving at full speed.
5. All earlier stages still work. In particular a client that closes is removed, and a message of 65,536 bytes still reaches a healthy client whole.

The `select` timeout must be short enough that the loop sees the stop flag from stage 9. A 100 ms timeout is what the author used. Remember the `FD_SETSIZE` define from stage 9.

## How it is tested

The test compiles `main.cpp` (and only that; other code goes in headers) to `.build/bus.exe`:

```
g++ -std=c++20 -O2 -pthread -static -Wall -I <your folder> main.cpp -o .build/bus.exe -lws2_32
```

It connects a subscriber that never reads, and healthy subscribers, publishes a large volume, and checks that the healthy ones receive every message, in order, at a good rate. A client that falls behind by less than 1 MiB for a while must not be dropped: it gets everything later. The stuck one is cut off with `E` (text `slow`) or closed. Timing depends on the machine and on what else runs, so the test checks whether the healthy clients are held back, not an exact speed.

## Common mistakes

- A blocking `send` anywhere. One blocked call stops everyone.
- Treating a `send` that takes less than you asked as an error. It is normal. Keep the rest.
- Treating `WSAEWOULDBLOCK` as a reason to close the client.
- Not rebuilding the `fd_set`s on each pass.
- Counting only new bytes, not what is already pending.
- Dropping the client without its `E` frame, or cutting a frame in half and then sending `E` in the middle of it.
- Spinning at 100 percent CPU because the write set holds clients that cannot send. Only put a client in the write set if it has bytes pending.
- Closing a socket at once after `E`, so Windows resets it and the client never reads `E`.

## How real systems do it

Message brokers handle a slow consumer with a limit and a policy. NATS caps the bytes it buffers for each connection (`max_pending`, 64 MB by default) and closes a connection whose writes stay blocked longer than `write_deadline` (10 seconds by default). Kafka takes a different approach: producers never wait for consumers, and events stay in the topic after they are read, so a slow reader does not hold back the writers or the other readers. Both keep memory bounded, which is the point of this stage. The trade-off is that a disconnect is blunt: the client loses its place and must reconnect, which is why this course's broker sends an `E` frame first.

## Explain it back

What exactly blocks in the first failure, and which part of the design removes it? Why does the broker keep a limit instead of growing the outbox? How does Kafka keeping events in the topic change what a slow reader can cost the writers? What does the client lose when it is cut off, and what does it find out?
