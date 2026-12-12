## What you are building

Your `Ring` from stage 1 works with one thread. In this stage it must work when one thread pushes and another thread pops at the same time, with no lock. This pattern is called **SPSC**: single producer, single consumer. The producer is the thread that pushes. The consumer is the thread that pops.

You keep the same class and the same four members. You change how the counters are stored and read.

## The idea

A **thread** is a path of execution inside a program. Two threads run at the same moment on two cores of the processor, and they share the program's memory. In C++ you start one with `std::thread t(function);` and wait for it with `t.join();`. Compile with `-pthread`.

Now give your stage 1 ring to two threads. It looks fine, but it is broken in two ways. Here is a real run. The ring has plain `std::size_t` counters. One thread pushes 20 million numbers, 0, 1, 2 and so on. The other pops them and checks that each is one more than the last. Compiled with `-O2`, 19,532 items came out in the wrong order. The same program compiled without optimization was correct, which is what makes this bug cruel.

Here is a second, smaller program. One thread sets `data = 42; ready = true;` after 100 ms. The main thread does `while (ready == false) {}` and then prints `data`. With plain variables:

- at `-O1` it never finishes (it was stopped after 5 seconds),
- at `-O2` it finished every time, but printed `data=0`.

Both are real runs. They happen for two reasons.

1. **The compiler assumes one thread.** It sees that nothing in the loop changes `ready`, so it reads it once and keeps it in a register, a place inside the processor. The loop then spins forever.
2. **Order is not kept.** The compiler and the processor may carry out writes in a different order than you wrote them, and another core may see them in yet another order. The reader saw `ready` true but not yet `data`.

The fix is `std::atomic<T>` from `<atomic>`. An atomic variable can be read and written by several threads without a data race, and the compiler must really read it each time. You choose how strict the order is with a **memory order**:

```cpp
std::atomic<std::size_t> tail{0};
tail.store(n + 1, std::memory_order_release);
std::size_t t = tail.load(std::memory_order_acquire);
```

- `memory_order_relaxed`: only the variable itself is safe. No promise about other memory.
- `memory_order_release` on a store: everything this thread wrote before the store is visible to any thread that reads the stored value with acquire.
- `memory_order_acquire` on a load: if it sees a value stored with release, then it also sees everything written before that store.

Think of release as sealing an envelope and acquire as opening it. If you see the sealed envelope, you also see what was put in before sealing. The default, `seq_cst`, is stricter than both and slower. You will see by how much in stage 3.

Apply it to the ring. The producer writes the item into the slot, and only then publishes it: `tail.store(tail + 1, release)`. The consumer reads `tail` with `acquire`. If it sees the new tail, it is guaranteed to see the item in the slot. The other way round, the consumer finishes reading a slot and does `head.store(head + 1, release)`. The producer loads `head` with `acquire` before it reuses that slot. Each counter has exactly one writer: only the producer writes `tail`, only the consumer writes `head`. That is why no lock and no compare-and-swap is needed. A thread may read its own counter with `relaxed`, because nobody else changes it.

## Your task

Keep `Ring<T, N>` with the same members and rules as stage 1. Now it must be safe when exactly one thread calls `try_push` and exactly one other thread calls `try_pop` at the same time.

1. The two indices are `std::atomic<std::size_t>`. The slots stay plain `T`.
2. Publish with release, read the other side's index with acquire.
3. No `std::mutex`, no spinning inside `try_push` or `try_pop`. They return at once.
4. `size()` may be approximate while both threads run, but only on the safe side: if the producer sees room, its next `try_push` must succeed, and if the consumer sees an item, its next `try_pop` must return it. Reading both indices with acquire gives you this for free. It must be exact when both are idle. The test makes each thread wait by calling `size()` in a loop, so an index that is a plain integer gets read once and the loop never ends.
5. Nothing is lost, repeated or reordered.

## How it is tested

As in stage 1, the test compiles its own program with your `bus.hpp`:

```
g++ -std=c++20 -O2 -pthread -static -Wall -I <your folder> <file>.cpp -o <exe> -lws2_32
```

One thread pushes 20 million items and another pops them. The test checks that every item arrives, in order, none lost, none repeated. It does this several times, and each run has a time limit, because a broken ring often hangs instead of failing. When the ring is full or empty the test's loops give up the processor with `std::this_thread::yield()`. Running more spinning threads than cores makes everything slow, so your own test programs should do the same. A non-atomic version usually hangs or loses items at `-O2`. A failure message says where the first wrong item was.

## Common mistakes

- Plain `std::size_t` counters. It may pass once at `-O0` and fail at `-O2`.
- Writing the slot after the `tail` store. The consumer may then read an old item.
- Using `relaxed` for the cross-thread loads and stores. It is the same bug in a new coat.
- Two writers for one counter. If you wanted both threads to push, that is stage 5.
- Reading the same atomic twice in one call and using both answers. It can change between the two reads. Read once into a local variable and use that.

One honest limit: on x86, the processor in most PCs, some wrong memory orders still give the right answer, because x86 keeps most writes in order by itself. A ring with a wrong order can pass here and fail on an ARM processor, such as a phone or a recent Mac. The tests cannot see that. Follow the release and acquire rule above even when a looser version seems to work.

## Explain it back

What did the compiler do to the `ready` loop, and why is that legal for a single thread? Which store in the ring plays the role of the sealed envelope? Why does each counter need only one writer?
