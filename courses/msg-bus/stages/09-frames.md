## What you are building

Part 2 starts here. Until now the bus lived inside one program. Now it becomes a **broker**: a separate program that other programs connect to over the network. In this stage the broker accepts connections, reads **frames** (the messages of the wire format below) however the bytes arrive, and answers bad input with an error. It does not route yet. You write it in `main.cpp` and run it as `.build/bus.exe serve PORT`.

## The idea

**Processes and threads.** Threads in one process share memory, as your rings did. Two processes have separate memory, so they send bytes through the operating system, usually with **TCP**.

**TCP is a stream of bytes.** A TCP connection carries bytes in order and without loss, like a pipe, but it does not keep message boundaries. If a client sends two messages of 10 bytes, the broker may read 20 bytes in one `recv`, or 7 and then 13. A message can be split across reads, and several can merge into one. `recv` returns "some bytes", not "one message".

The answer is **framing**: the sender writes the length first. A frame is:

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

Real bytes. Subscribe to `news`: `05 00 00 00 53 6e 65 77 73`. Publish `hi` to `a`: `05 00 00 00 50 61 00 68 69`. Shut down: `01 00 00 00 58`. The broker keeps a **buffer** for each client and appends every `recv` to it. Then it repeats: with fewer than 4 bytes, stop. Read `L`. If `L` is bad, send an error at once, without waiting for a body that may never come. With fewer than `4 + L` bytes, stop. Otherwise handle the frame, remove its bytes, and loop.

**Winsock** is the Windows socket library. Step by step:

1. `#include <winsock2.h>` and `<ws2tcpip.h>`, and link with `-lws2_32`.
2. Call `WSAStartup(MAKEWORD(2, 2), &data)` first (0 means success) and `WSACleanup()` last.
3. `socket(AF_INET, SOCK_STREAM, IPPROTO_TCP)`, then `bind` to `127.0.0.1` and the port, `listen`, and `accept` returns a socket for each client.
4. `recv(sock, buf, len, 0)` returns the bytes read, 0 if the client closed, or `SOCKET_ERROR`.
5. A **non-blocking** socket (`u_long on = 1; ioctlsocket(sock, FIONBIO, &on);`) never waits: `recv` and `accept` fail at once with `WSAEWOULDBLOCK` (see `WSAGetLastError()`) when there is nothing to do.
6. `select` waits until some of many sockets are ready. In a loop, build an `fd_set` of the listening socket and all clients, call `select` with a 100 ms timeout, then `recv` from each client marked readable.

One trap. An `fd_set` holds at most `FD_SETSIZE` sockets, and on Windows the default is **64**. Adding more is silently ignored: a test program that added 70 sockets to a default set ended with a count of 64. The broker needs 65 or more, so put `#define FD_SETSIZE 512` before the first include that pulls in `winsock2.h`: make it the very first line of `main.cpp`. Include `winsock2.h` before `windows.h`.

## Your task

Build `serve PORT`:

1. Listen on 127.0.0.1 and `PORT` only. Print `READY` and a newline on standard output, flushed, once connections are accepted.
2. Accept at least 64 clients at once.
3. Read frames with any splitting or gluing. No routing yet: accept `S`, `U` and `P` and ignore them.
4. A bad length (0, or more than 65,602), an unknown kind, or an invalid topic is answered with an `E` frame and that client is closed. Other clients carry on. A valid topic is 1 to 64 characters from `A-Z a-z 0-9 _ . -`. For `P`, the topic is the bytes before the first zero byte, and a `P` with no zero byte also gets `E`.
5. `X` with an empty body stops the broker. `X` with any body gets `E`.
6. The broker runs until some client sends `X` or its **standard input ends**. Then it closes all connections and exits with code 0 within 2 seconds. Tests keep standard input open as a pipe. A second thread blocked in `fread(stdin)` that sets a `std::atomic<bool>` works well; your `select` timeout lets the main loop see it.

After sending `E`, do not call `closesocket` at once: if the client still has data in flight, Windows may reset the connection and the client loses the `E`. Call `shutdown(sock, SD_SEND)` and close about a second later.

## How it is tested

The test compiles only `main.cpp` to `.build/bus.exe`. Other `.cpp` files are not compiled, so put code in headers:

```
g++ -std=c++20 -O2 -pthread -static -Wall -I <your folder> main.cpp -o .build/bus.exe -lws2_32
```

Expect the test to wait for `READY`, send good frames cut at different points or glued together, send bad frames, and open 64 clients at once. It checks the `E` replies, that only the bad client is closed, and that `X` stops the process.

## Common mistakes

- Treating one `recv` as one frame.
- Forgetting `WSAStartup`: every socket call then fails.
- Setting `FD_SETSIZE` after the include.
- Waiting for the body of a frame whose length is 4 billion.
- Closing right after `E`, so the client sees a reset and not the error.
- Not flushing `READY` with `std::fflush(stdout)`.

## Explain it back

Why can one `recv` return half a frame? What happens to the 65th socket in a default Windows `fd_set`?
