The stages are done when their tests pass. These ideas go past what the tests can check. Each one is a real limit of this project, and a good answer when someone asks "what would you do next?" Pick one, try it, and write down what you measured.

## Run it where memory order matters

The tests run on x86 with Windows, where the processor keeps loads and stores in order. Some real bugs never show up there: a plain integer used as an index, or a missing `acquire`. On an ARM processor they can. Places to try:

- An ARM machine: an Apple Silicon Mac, a Raspberry Pi 4 or 5, or an ARM phone with Termux.
- A free ARM cloud machine. GitHub Actions has ARM Linux runners for public repositories, and some cloud providers have a free ARM tier. Check the current terms before you sign up.
- ThreadSanitizer (`-fsanitize=thread`) on Linux or macOS. It finds data races without needing ARM. WSL2 on your Windows laptop is enough.

To do this you must port the Windows parts: `winsock2.h` becomes POSIX sockets, and `SetThreadAffinityMask` becomes `pthread_setaffinity_np` (Linux) or nothing at all (macOS).

## Measure on a quiet machine

Your numbers came from a laptop with other programs running. On Linux you can reserve cores for the test (`isolcpus`, or `taskset`) and fix the CPU speed. Compare how much the 99th percentile changes.

## Compare with more systems

[Aeron](https://github.com/real-logic/aeron) is a messaging system built for low latency. [LMAX Disruptor](https://github.com/LMAX-Exchange/disruptor) is the classic ring buffer design. Read how they handle many readers.

## Go between processes

Put the ring in shared memory, so two separate programs can use it without sockets. This is how many trading systems work.
