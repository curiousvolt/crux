## What you are building

This is the last stage. You add a command, `bus.exe bench`, that measures your own queues and prints the results. Then a last check shows that the broker still works as a whole. After that you read your numbers and decide how to describe the project honestly.

## The idea

A claim like "fast" means nothing without a number, and a number means nothing without saying how it was measured. `bench` runs three measurements, with no network:

1. **SPSC throughput.** One producer thread pushes 64-bit numbers into your `Ring<std::uint64_t, 1024>` and the main thread pops them. Messages per second is items times 1,000,000,000 divided by elapsed nanoseconds.
2. **MPSC throughput.** Several producer threads push into your `MpscQueue<std::uint64_t, 1024>` and the main thread pops. Four producers is a good choice, as in stage 5. The test does not fix the number.
3. **Ping-pong latency.** Two threads and two rings, one per direction. Thread A reads `now_ns()`, pushes a number into ring `there`, and waits for it in ring `back`. Thread B pops from `there` and pushes the same number into `back`. When it returns, A reads `now_ns()` again. The difference is one **round trip**. Record 200,000 of them in a `Histogram`. Run about 10,000 rounds first and do not record them, because the first rounds are slow while caches fill.

In timed loops a waiting thread just retries.

Real results from the finished program on this machine (16 logical cores), three runs:

| Line | Run 1 | Run 2 | Run 3 |
|---|---|---|---|
| `spsc_msgs_per_sec` | 170,607,850 | 221,638,328 | 208,432,555 |
| `mpsc_msgs_per_sec` | 18,926,901 | 16,391,373 | 19,320,978 |
| `pingpong_p50_ns` | 200 | 200 | 300 |
| `pingpong_p99_ns` | 400 | 400 | 500 |
| `pingpong_max_ns` | 40,200 | 168,600 | 213,100 |

How to read it:

- SPSC is about ten times faster than MPSC. One producer needs no coordination. Four producers fight over one counter, and every claim is a compare and swap.
- The median round trip is 200 to 300 ns, close to the clock's steps of 100 ns (stage 4), so it is good to about plus or minus 100 ns.
- The 99th percentile is near the median, but the **maximum** is hundreds of times higher: 40 to 213 microseconds. That is the operating system pausing a thread. An average would hide it.
- SPSC differs by 30 percent between runs. Report a range, and say what you ran.

For contrast, the broker of stage 10 had a median round trip of about 101 microseconds and passed about 3.2 million small messages per second. Crossing a process and the kernel costs about 500 times a hop between two threads.

### What you built, and what it is not

From the standard library alone you built a ring buffer safe for two threads and tuned against false sharing, a latency histogram, a queue for many producers, a broadcast queue, a topic bus that never waits, and a TCP broker with framing, routing and a limit for slow clients.

It is a teaching project. It has no passwords or encryption. It stores nothing, so a restart loses everything. It runs on one machine, IPv4 loopback only, on Windows. A slow reader loses messages, and a message to nobody vanishes. The broker uses one thread, so it uses one core. It was tested on x86, which forgives some wrong memory orders, so bugs may appear on ARM that never showed here.

### Describing it truthfully

Use your own numbers from your own runs, and say where. With the numbers above, true statements would be:

- "A single-producer single-consumer ring buffer in C++20 that moves 170 to 220 million 8-byte messages per second between two threads on a 16-thread Windows laptop, against about 9 million for a mutex and `std::deque` queue measured the same way."
- "A median round trip between two threads of about 200 ns, and a worst case of 40 to 200 microseconds, on a clock with 100 ns steps."
- "A single-threaded TCP broker with `select` and non-blocking sockets that cuts off a client whose backlog passes 1 MiB, so one stuck subscriber does not slow the others."

Do not say "production ready" or "faster than" a product you did not measure. Name the machine and the number of runs.

## Your task

Add the command `bench` to `main.cpp`, next to `serve PORT`. It takes no other arguments. It prints exactly these five lines, in this order, each a name, one space and an integer, and nothing else on standard output:

```
spsc_msgs_per_sec N
mpsc_msgs_per_sec N
pingpong_p50_ns N
pingpong_p99_ns N
pingpong_max_ns N
```

1. Use your stage 3 ring, stage 5 queue and stage 4 histogram. No broker is needed.
2. Both throughputs are above 1,000,000.
3. The percentiles are round trips in nanoseconds from your `Histogram`. `p50 <= p99 <= max`, and `p50` is between 20 and 100,000.
4. Keep the run short, a few seconds at most. The finished program takes about 0.7 seconds.
5. `serve PORT` still works as before.

## How it is tested

Only `main.cpp` is compiled, so other code must come in as headers:

```
g++ -std=c++20 -O2 -pthread -static -Wall -I <your folder> main.cpp -o .build/bus.exe -lws2_32
```

The test runs `bus.exe bench` and checks the five names, the integers, their order and the sanity rules above. Then it starts the broker for a final round trip test: 8 clients, 2,000 messages, all delivered, in order. A `p50` of 0 means you timed an event too short for the clock.

Last, your broker is compared with a real one. The test downloads [nats-server](https://github.com/nats-io/nats-server) v2.15.3 from its GitHub release (SHA-256 checked, kept in `~/.crux/vendor`), a widely used message broker written in Go, and starts it next to yours. One client subscribes to a topic and then publishes a 64-byte message on it and waits for it to come back, 2,000 times. The same Python client code talks to both brokers, in 3 rounds that alternate who goes first. Your median round trip must be at most 2 times nats-server's. On the machine the course was built on, the reference broker measured 84 to 86 microseconds and nats-server 117 to 121: most of that time is the Python client and Windows sockets, so a broker that does its job well lands close to nats-server. A broker that sleeps 1 ms between looks at its sockets measured 15,000 microseconds, 132 times nats-server's. The message prints both brokers' median and 99th percentile, which is the number to put in your README.

## Common mistakes

- Timing one round trip with a clock of 100 ns steps. Time many and use the histogram.
- Recording the warm-up rounds.
- Printing extra text on standard output. Use standard error for notes.
- Counting items before the producers start, or stopping the clock before the last pop.

## Explain it back

Why is the maximum so much larger than the median, and which do you report to someone choosing a bus? Why is the MPSC number lower than the SPSC one? Which two limits of your project would you fix first?

## Going further

You are done with the tested part. The ideas below are not tested. Each one is a real limit of this project, and a good answer when someone asks "what would you do next?" Pick one, find out where you could run it, and write down what you measured.

**Run it where memory order matters.** The tests run on x86 with Windows, where the processor keeps loads and stores in order. Some real bugs never show up there: a plain integer used as an index, or a missing `acquire`. On an ARM processor they can. Places to try:

- An ARM machine: an Apple Silicon Mac, a Raspberry Pi 4 or 5, or an ARM phone with Termux.
- A free ARM cloud machine. GitHub Actions has ARM Linux runners for public repositories, and some cloud providers have a free ARM tier. Check the current terms before you sign up.
- ThreadSanitizer (`-fsanitize=thread`) on Linux or macOS. It finds data races without needing ARM. WSL2 on your Windows laptop is enough.

To do this you must port the Windows parts: `winsock2.h` becomes POSIX sockets, and `SetThreadAffinityMask` becomes `pthread_setaffinity_np` (Linux) or nothing at all (macOS).

**Measure on a quiet machine.** Your numbers came from a laptop with other programs running. On Linux you can reserve cores for the test (`isolcpus`, or `taskset`) and fix the CPU speed. Compare how much the 99th percentile changes.

**Compare with more systems.** [Aeron](https://github.com/real-logic/aeron) is a messaging system built for low latency. [LMAX Disruptor](https://github.com/LMAX-Exchange/disruptor) is the classic ring buffer design. Read how they handle many readers.

**Go between processes.** Put the ring in shared memory, so two separate programs can use it without sockets. This is how many trading systems work.
