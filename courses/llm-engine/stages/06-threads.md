## What you are building

Your `matvec` from stage 5 uses one core. A modern processor has several, and the matrix product is easy to share between them. Here you make `matvec` split its work between **threads**, and you add one function to control it:

```cpp
void set_threads(int n);   // namespace llm: matvec uses n threads from now on (1 means no extra threads)
```

The signature of `matvec` does not change. The default, before anyone calls `set_threads`, is 1 thread.

The test times 100 matrix products on one real 3072 x 1024 weight matrix of the model. With `min(4, cores)` threads it must be at least **1.5 times as fast** as with 1 thread (1.25 times if the test uses 2 or 3 cores), and it must give the same numbers.

## The idea

### Threads in one paragraph

A **thread** is a path of execution inside your program. All the threads of a program see the same memory, and the operating system runs them on different cores at the same time. In C++ you make one with `std::thread t(function, arguments...);` and later wait for it with `t.join();`. See [cppreference: std::thread](https://en.cppreference.com/w/cpp/thread/thread).

### Why matvec splits so well

Look at `out[r] = dot(row r of W, x)`. Every output element depends on `x` and on its own row, and on nothing else. Rows do not need each other's results. So give each thread a **range of rows**. The ranges must be contiguous and must together cover every row exactly once, and the last range must end at `rows`, even when `rows` is not divisible by the thread count. Each thread:

- only **reads** `W` and `x`, which is safe from any number of threads, and
- only **writes** `out[r]` for its own rows, so no two threads ever write the same memory.

When no memory is written by two threads, you need no locks at all. And since each row is added up in the same order as in the single-thread version, the numbers come out the same as with one thread. That is exactly what the test checks: `matvec` on the first matrix and on the output matrix, with 1 thread and with `n` threads, must agree to `1e-5` relative. If the numbers differ, two threads are probably writing the same elements, or the split leaves out rows.

### A thread per call, or a pool?

The simplest version creates `n - 1` threads inside each `matvec`, gives each a chunk, does the last chunk itself, and joins. It is correct, but each thread you start costs tens of microseconds, and one token makes 197 `matvec` calls. Later (stage 7) a whole 1024-by-1024 matrix takes about as long as starting a thread does, so this version would give no speed-up at all. Try it if you like, and measure.

A **thread pool** starts the workers once and keeps them alive. The calling thread hands them a job, takes a share of the work itself, and waits until everyone is done. The pool needs one operation: run a function over ranges of the index range `[0, n)`, split among the threads, and return only when all ranges are done. `matvec` first prepares what all threads share, then runs that operation with a function that computes the rows of its range.

Inside the pool, each worker repeats: wait for a job, run its chunk, say it is done. There are two usual ways to wait.

1. **Mutex and condition variable.** The worker sleeps in `std::condition_variable::wait`. The caller sets the job, calls `notify_all`, takes its own chunk, and then waits on a counter of finished workers. Simple and correct. Waking a sleeping thread takes a few tens of microseconds.
2. **Spinning on an atomic.** The worker loops, reading an `std::atomic` counter ("generation") until the caller increments it. It reacts in well under a microsecond, but burns a core while waiting. A common compromise, and what llama.cpp does: spin for a while, then sleep (on a condition variable, or with C++20's `std::atomic::wait`). A worker that spins forever keeps every core busy even when the program is idle, for example while `chat` waits for the next message, and when other programs need the processor the system takes cores away from it in the middle of a job, which makes your timings jump.

Start with the first. It passes this stage. If you want more speed in stage 7, try the second.

If you use atomics: a writer thread publishes a job and the others must see the job's data, not only the flag. Use `store(..., std::memory_order_release)` on the flag and `load(std::memory_order_acquire)` when reading it. That pair guarantees that everything written before the release store is visible after the acquire load. The default `seq_cst` order also works, just slower. See [cppreference: std::memory_order](https://en.cppreference.com/w/cpp/atomic/memory_order).

### set_threads

`set_threads(n)` starts or stops workers so there are `n - 1` of them (the caller is the n-th thread). The test calls it once before the timing, with 1 and with `n`. A solid version also handles being called again with a different `n`: stop the old workers (set a "stop" flag, wake them, join them), then start new ones. With `n == 1`, `matvec` should not touch any thread machinery.

A pool lives for the whole program, so keep it in a function-local `static`. **Make it shut down cleanly**: when the program ends, the pool's destructor must wake the workers and join them. A worker still asleep when `main` returns can hang the program on exit, and the test would then report a time-out.

### How many threads, and what to expect

`std::thread::hardware_concurrency()` counts logical processors, which with hyper-threading is twice the number of real cores. Two threads on one core's two halves do not run twice as fast. The test uses the number of physical cores. Standard C++ has no call for that: `hardware_concurrency() / 2` is a good default on machines with two threads per core (the reference uses it), and on Windows `GetLogicalProcessorInformation` gives the exact count. Your own default only matters when you run the program by hand; the tests always pass `--threads`.

You might expect 4 threads to be 4 times as fast. With slow code, it nearly is: the processor spends its time on arithmetic, and more cores means more arithmetic per second. The test needs only 1.5 times, so your plain code passes easily if the threads really share the work.

With fast code the picture changes. One token reads every weight of the model once, which is about 639 MB. A processor core cannot pull data out of memory faster than a few tens of GB per second in total. Once the threads together read memory as fast as the memory delivers it, more threads wait for the same memory bus and nothing gets faster. It is the **memory bandwidth** limit. With the finished engine of stage 7, 4 threads are only about 2.3 times as fast as 1, on the course's reference machine, a Ryzen 7 7840HS with 8 cores. That is why the test times one small matrix that fits in the processor's cache, where memory speed does not decide the result. Even there, the reference reaches only about 2 times with 4 threads, because each call takes a fraction of a millisecond and starting the workers costs a few microseconds. Ratios on other computers will differ.

## Your task

1. Add a thread pool (or per-call threads) and `void set_threads(int n)` in `namespace llm`, in the header with `matvec`.
2. Make `matvec` split its rows over the threads. The result must not depend on the number of threads.
3. Use `n = 1` as the default, and make the one-thread path fast and free of pool overhead.
4. Make sure the program exits cleanly with the pool alive.

If your `matvec` first prepares something shared (such as a rounded copy of `x` in stage 7), do that **before** the split, once, and let the workers read it.

## How it is tested

The test builds a small program that includes `llm.hpp` and reads the model file into memory. It takes one real weight matrix, a feed-forward `up` matrix of 3072 rows by 1024 values (3.3 MB in 8-bit form), and calls `set_threads(T)` and then `matvec` on it 100 times in a row, with `T` threads. A matrix that small stays in the processor's cache, so the test measures how well your threads share the work, not how fast memory is. (With the whole 640 MB model, fast code is limited by memory speed and gains little past two or three threads; stage 7 times that case.)

The test finds the number of physical cores `c` and uses `n = min(4, c)`. If the computer has one core, it stops with a message, because the speed-up cannot be measured: that is not your fault. The program first runs once to warm up. Then it takes the median of 3 timings with 1 thread and of 5 timings with `n` threads. The speed-up is `t1 / tn`. It must be at least 1.5 with 4 threads (1.25 with 2 or 3). The reference gets about 1.6 to 2.3 here, less when other programs are busy: each call is only a fraction of a millisecond, so waking the workers is a real part of the cost. A pool whose workers wait by spinning (checking an atomic counter in a loop) wakes faster than one that sleeps on a condition variable. The test also compares the outputs for 1 and `n` threads, element by element, with relative error `1e-5` (or absolute, for values below 1). If one differs, the message names the row.

The message always shows both times and the speed-up, for example `... ms with 1 thread, ... ms with 4 threads: ... times as fast.` Set `CRUX_SKIP_TIMING=1` to check only that the program runs.

## Common mistakes

- Creating the threads but running the work on the caller thread only, so nothing is parallel.
- Giving every thread the same range, or leaving out the last rows when `rows` is not divisible by `n`. The last chunk must end at `rows`, not beyond it.
- Two threads adding into a shared variable: a **data race**. Each thread must use its own variables or its own part of `out`.
- Not waiting for all workers before `matvec` returns, so the caller reads `out` too early.
- A worker that starts late and misses the job (a lost wake-up). With a condition variable, always `wait` with a predicate (for example a job counter), so a missed `notify` does not matter.
- Starting threads inside every call and finding the result is slower than one thread.
- Not stopping the workers at the end of the program.
- Passing a pointer to a temporary that is gone before the workers finish. The caller must stay in `parallel_for` until all are done.

## How real engines do it

llama.cpp keeps its worker threads alive between operations, as your pool does. Waking sleeping threads takes time, so an engine can keep them waiting for work. The cost is that idle workers use CPU time, so a program that waits for user input can waste power. Engines that run on a server trade this off the other way, because a busy server benefits more from low latency than from idle power.

## Explain it back

Why do the rows of a matrix product need no locks, and why is the result with 8 threads exactly equal to the result with 1? What does a thread pool save compared with starting threads in every call? What is memory bandwidth, and why does it limit the speed-up of fast code on the whole model more than on one small matrix? What can go wrong if the program ends while workers are still waiting?

Why does the speed-up from threads stop at two or three threads for the whole model, but not for one small matrix? What would you measure to tell the two causes apart?
