## What you are building

Part 2 starts here. Until now the bus lived inside one program. Now it becomes a **broker**: a separate program that other programs connect to over the network. In this stage the broker accepts connections, reads **frames** (the messages of the wire format below) however the bytes arrive, and answers bad input with an error. It does not route yet. You write it in `main.cpp` and run it as `.build/bus.exe serve PORT`.

## The problem

**Processes and threads.** Threads in one process share memory, as your rings did. Two processes have separate memory, so they send bytes through the operating system, usually with **TCP**.

**TCP is a stream of bytes.** A TCP connection carries bytes in order and without loss, like a pipe, but it does not keep message boundaries. If a client sends two messages of 10 bytes, the broker may read 20 bytes in one `recv`, or 7 and then 13. A message can be split across reads, and several can merge into one. `recv` returns "some bytes", not "one message".

## The wire format

A frame is:

- 4 bytes: the length `L`, a 32-bit number in **little-endian** order (least significant byte first), so 5 is `05 00 00 00`.
- `L` bytes: one byte of **kind**, then the **body**.

`L` counts everything after the 4 length bytes. It is from 1 to 65,602: 1 (kind) + 64 (longest topic) + 1 (zero byte) + 65,536 (largest payload).

| Kind | From | Body |
|---|---|---|
| `S` subscribe | client | the topic |
| `U` unsubscribe | client | the topic |
| `P` publish | client | the topic, one byte 0, then the payload |
| `M` message | broker | the topic, one byte 0, then the payload |
| `X` shutdown | client | empty |
| `E` error | broker | a short text. The broker then closes that connection |

Real bytes. Subscribe to `news`: `05 00 00 00 53 6e 65 77 73`. Publish `hi` to `a`: `05 00 00 00 50 61 00 68 69`. Shut down: `01 00 00 00 58`.

## Questions that lead to the design

- The broker keeps a buffer for each client and adds every `recv` to it. When can it read a length? What must it do when it has fewer than 4 bytes, and when it has fewer than `4 + L`?
- If the length is bad, must the broker wait for a body that may never come? What should it do at once?
- After a frame is handled, what happens to its bytes in the buffer, and how does the loop continue?
- How can one loop wait on the listening socket and many client sockets without blocking on any one of them? What does `select` need, and what does it return?

## Winsock

**Winsock** is the Windows socket library. The calls you will need are `WSAStartup` (first, 0 means success) and `WSACleanup` (last), `socket`, `bind`, `listen`, `accept`, `recv`, `send`, `closesocket`, `shutdown`, `ioctlsocket` with `FIONBIO` for a non-blocking socket, `WSAGetLastError`, and `select`. Include `<winsock2.h>` and `<ws2tcpip.h>`, and link with `-lws2_32`. Bind to `127.0.0.1`.

On a non-blocking socket, `recv` and `accept` fail at once with `WSAEWOULDBLOCK` when there is nothing to do. `recv` returns the bytes read, 0 when the client closed, or `SOCKET_ERROR`.

One trap. An `fd_set` holds at most `FD_SETSIZE` sockets, and on Windows the default is **64**. Adding more is silently ignored: a test program that added 70 sockets to a default set ended with a count of 64. The broker needs 65 or more, so `#define FD_SETSIZE 512` must come before the first include that pulls in `winsock2.h`. Make it the very first line of `main.cpp`.

## Your task

Build `serve PORT`:

1. Listen on 127.0.0.1 and `PORT` only. Print `READY` and a newline on standard output, flushed, once the broker is listening.
2. Accept at least 64 clients at once.
3. Read frames with any splitting or gluing. No routing yet: accept `S`, `U` and `P` and ignore them.
4. A bad length (0, or more than 65,602), an unknown kind, or an invalid topic is answered with an `E` frame and that client is closed. Other clients carry on. A valid topic is 1 to 64 characters from `A-Z a-z 0-9 _ . -`. For `P`, the topic is the bytes before the first zero byte, and a `P` with no zero byte also gets `E`.
5. `X` with an empty body stops the broker. `X` with any body gets `E`.
6. The broker runs until some client sends `X` or its **standard input ends**. Then it closes all connections and exits with code 0 within 2 seconds. Tests keep standard input open as a pipe. A second thread blocked reading standard input that sets a `std::atomic<bool>` is one way to see the end; how does the main loop notice it?

After sending `E`, do not close the socket at once: if the client still has data in flight, Windows may reset the connection and the client loses the `E`. Think about which shutdown call tells the client no more data is coming, and when to close.

## How it is tested

The test compiles only `main.cpp` to `.build/bus.exe`. Other `.cpp` files are not compiled, so put code in headers:

```
g++ -std=c++20 -O2 -pthread -static -Wall -I <your folder> main.cpp -o .build/bus.exe -lws2_32
```

It waits for `READY`, sends good frames cut at different points or glued together, sends bad frames, and opens 64 clients at once. It checks the `E` replies, that only the bad client is closed, and that `X` stops the process.

## Check it by hand

Send the nine bytes `05 00 00 00 53 6e 65 77 73` one byte at a time, then send two copies glued together. Does your broker treat both the same way? If it answers `E` to a good frame, print the length you decoded. The length is little-endian, least significant byte first.

## Common mistakes

- Treating one `recv` as one frame.
- Forgetting `WSAStartup`: every socket call then fails.
- Setting `FD_SETSIZE` after the include.
- Waiting for the body of a frame whose length is 4 billion.
- Closing right after `E`, so the client sees a reset and not the error.
- Not flushing `READY` with `std::fflush(stdout)`.

## How real systems do it

Real servers avoid the 64-socket limit of `select` by using a kernel event interface: `epoll` on Linux and I/O completion ports on Windows. `epoll` tells the program which sockets are ready, without scanning a fixed set on every call. IOCP works differently: the program starts overlapped operations, and the system queues a completion packet when each one finishes, so IOCP is completion-based, not readiness-based (Microsoft, I/O completion ports). Protocols also differ in how they mark message boundaries. NATS, for example, sends text lines that carry the byte count of the payload, while this course uses a binary length prefix. A length prefix is simple and fast to parse, but a bad length must be caught before the broker waits for the body.

## Explain it back

Why can one `recv` return half a frame? What happens to the 65th socket in a default Windows `fd_set`? If the broker served ten thousand clients, what would `select` cost on each pass, and what would `epoll` or I/O completion ports change?
