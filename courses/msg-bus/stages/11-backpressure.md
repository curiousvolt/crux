## What you are building

In stage 8 a slow subscriber could not stop the publisher. The network broker must give the same promise. A client can stop reading: its program froze, or its network is slow. The broker holds messages for it, and the pile grows. This stage makes the broker safe: one thread, no call that can block on one client, an upper limit on what is held for each client, and a clean way to cut off a client that falls behind.

## The idea

First see the failure. Suppose the broker uses ordinary blocking sockets and loops over subscribers calling `send`. The operating system keeps a **send buffer** for each connection, a limited amount of memory for bytes that were sent but not yet taken by the other side. If the client does not read, its buffer fills, and then `send` **blocks**: the call does not return until there is room. Now the broker thread is stuck, and it serves nobody else. One frozen client freezes everyone.

Now the second failure: the broker avoids blocking by keeping every unsent message in memory. A client that never reads takes more and more memory. Here is a real run: a publisher sends 20,000 messages of 4,096 bytes, which is about 82 MB, to two subscribers, one that reads and one that never does. Without a limit, the broker would hold about 82 MB for the stuck one, and a longer run would hold more.

The design has three parts.

**1. Non-blocking sockets.** With `ioctlsocket(sock, FIONBIO, &on)` set (stage 9), `recv` and `send` never wait. `send` may take all the bytes, some of them, or none. If it takes none it fails with `WSAEWOULDBLOCK`. The documentation of `send` says: on non-blocking stream sockets the number of bytes written can be anywhere between 1 and the requested length.

**2. An outbox per client, with `select` for writing.** You met the outbox in stage 10. Each routed frame is appended to it. After each pass, try to send what is pending. Keep a count of the bytes already sent, so a partly sent frame resumes at the right byte. A client with pending bytes is also put into the **write set** of `select`, so the loop wakes when its buffer has room again:

```cpp
fd_set readable, writable;
FD_ZERO(&readable); FD_ZERO(&writable);
FD_SET(listener, &readable);
for (auto& c : clients) {
    FD_SET(c.sock, &readable);
    if (c.pending() > 0) FD_SET(c.sock, &writable);
}
timeval timeout{0, 100000};          // 100 ms
select(0, &readable, &writable, nullptr, &timeout);
```

`select` changes the sets, so rebuild them on every pass. The first argument is ignored on Windows. The timeout makes sure the loop looks at the stop flags (stage 9) even when nothing happens. Remember the `FD_SETSIZE` define from stage 9: a set silently holds only 64 sockets otherwise.

**3. A limit.** The outbox may hold at most 1 MiB (1,048,576 bytes) of unsent data. When a routed message would make a client's pending bytes go over that, the client is too slow. Send it an `E` frame with the text `slow` (best effort: it may never read it) and drop the client. Its unsent messages are discarded so memory is freed. To keep the stream well formed, keep the one frame that is already partly sent, drop the whole frames after it, and then add the `E` frame. After `E`, shut down the sending side and close later, as in stage 9.

With this, one stuck client costs the broker at most 1 MiB, and never time.

Real results, for 20,000 messages of 4,096 bytes through the broker: the client that read got all 20,000 in about 0.67 seconds, about 30,000 messages per second (120 MB/s) both with a stuck client in the topic and without. The stuck client, when it finally started reading, found 44 to 48 complete messages and then the frame `E` with `slow`. The rest was cut. So the stuck client did not slow the other. Your numbers will differ.

Two honest notes. The operating system holds some bytes for each client in its own buffers too, so a client can fall quite far behind before your outbox starts to fill. And this is a teaching broker: a cut-off client learns of the loss only through the `E` frame, which it may never read.

## Your task

Extend `serve PORT`:

1. One thread runs the broker loop. All sockets are non-blocking. A second thread that only watches standard input is allowed.
2. Each client has an outbox. Frames are sent as the socket accepts them. Use `select` (or another method that never blocks on one client).
3. When a client's unsent bytes would exceed 1 MiB (more than 1,048,576), send it the frame `E` with the text `slow`, as well as you can, and remove it. Other clients are not affected.
4. A client that stops reading never delays delivery to the others. They keep receiving at full speed.
5. All earlier stages still work. In particular a client that closes is removed, and a message of 65,536 bytes still reaches a healthy client whole.

## How it is tested

The test compiles `main.cpp` (and only that; other code goes in headers) to `.build/bus.exe`:

```
g++ -std=c++20 -O2 -pthread -static -Wall -I <your folder> main.cpp -o .build/bus.exe -lws2_32
```

Expect it to connect a subscriber that never reads and healthy subscribers, publish a large volume, and check that the healthy ones receive every message, in order, at a good rate. The stuck one is cut off with `E` (text `slow`) or closed. Timing depends on the machine and on what else runs, so the test is about whether the healthy clients are held back, not about an exact speed.

## Common mistakes

- A blocking `send` anywhere. One blocked call stops everyone.
- Treating `send` returning less than you asked as an error. It is normal. Keep the rest.
- Treating `WSAEWOULDBLOCK` as a reason to close the client.
- Not rebuilding the `fd_set`s on each pass.
- Counting only new bytes, not what is already pending.
- Dropping the client without its `E` frame, or cutting a frame in half and then sending `E` in the middle of it.
- Spinning at 100 percent CPU because the write set is full of clients that cannot send. Only put a client in the write set if it has bytes pending, and use the `select` timeout.
- Closing a socket at once after `E`, so Windows resets it and the client never reads `E`.

## Explain it back

What exactly blocks in the first failure, and which part of the design removes it? Why does the broker keep a limit instead of growing the outbox? What does the client lose when it is cut off, and what does it find out?
