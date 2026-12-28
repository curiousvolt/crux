## What you are building

A message bus passes small messages from one part of a program to another, very fast. Its first piece is a **queue**: items go in at one end and come out at the other, in the same order. This stage builds the queue that the whole course rests on, a **ring buffer**, in a file called `bus.hpp`.

Only one thread uses it in this stage. Everything goes in `namespace bus`.

## The problem

A queue must take each item in and out in about the same short time, however many items are waiting. Two obvious choices fall short:

- A `std::vector` used as a queue moves every other item one place when you take the first one. With 1000 items waiting, one pop moves 999 of them.
- A `std::deque` avoids the moving, but it asks the memory allocator for new blocks as it grows. That takes an unpredictable time.

A ring buffer avoids both problems. It is a fixed array of `N` slots, used as a circle. It does not move items and does not allocate after it is built.

## Invariants to keep in mind

Use two counters that only ever go up:

- `tail` counts how many items were ever pushed. The next item goes into the slot for `tail`.
- `head` counts how many items were ever popped. The next item comes out of the slot for `head`.

Some questions to answer before you write code:

- How many items are inside, in terms of the two counters?
- When the counters never reset, how can `head == tail` mean empty but never mean full? What tells full apart from empty?
- If `N` is a power of two, which bits of a counter give the slot number? Why is that the same as taking the remainder after dividing by `N`?
- The counters are `std::size_t`. What happens to them after about 1.8e19 pushes, and does your "how many inside" answer still hold?

On the author's machine one push plus one pop on one thread took about 3.7 nanoseconds (billionths of a second). Your number will differ.

`std::optional<T>` holds either a `T` or nothing. `try_pop` returns it, so that "empty" can be told apart from every real value.

## Your task

Write in `bus.hpp`, inside `namespace bus`:

```cpp
template <class T, std::size_t N> class Ring
```

| Member | Rule |
|---|---|
| `bool try_push(const T&)` | Adds at the tail. Returns `false` and changes nothing when the ring is full. |
| `std::optional<T> try_pop()` | Removes from the head. Returns an empty optional when the ring is empty. |
| `std::size_t size() const` | The number of items inside now. |
| `static constexpr std::size_t capacity()` | Returns `N`. |

More rules:

1. The ring holds exactly `N` items.
2. `N` must be a power of two from 2 to 2^20 (1,048,576). Anything else must fail to compile, using `static_assert`. `std::has_single_bit(N)` from `<bit>` tells you whether `N` is a power of two.
3. Items come out in the order they went in (first in, first out), also after the counters have gone round the circle many times.
4. After the constructor, `try_push` and `try_pop` must not allocate memory. Allocating in the constructor is fine.
5. Only one thread uses the ring in this stage.
6. A ring of 2^20 eight-byte items is 8 MB, too big for a local variable. The slots must live on the heap, and `T` may be assumed default constructible and copyable.

`bus.hpp` must include every standard header it uses, because the test includes it first in a fresh file.

## How it is tested

The test writes a small program that does `#include "bus.hpp"`, compiles it in a temporary folder with your header, runs it, and reads what it prints. The command is:

```
g++ -std=c++20 -O2 -pthread -static -Wall -I <your folder> <file>.cpp -o <exe> -lws2_32
```

`-O2` turns on the optimizer. `-I` tells g++ to look for `bus.hpp` in your folder. Warnings are not failures, but a compile error is: the test shows the first 40 lines of compiler output. The compiler is `g++` from MSYS2 UCRT64, found on `PATH` or in `C:\msys64\ucrt64\bin`.

The test calls `try_push`, `try_pop`, `size()` and `capacity()` on rings of different sizes, including a ring of 2^20 items, and compares every answer with what a correct queue would give. Every failure tells you which call it made, with what, what was expected and what came back. It also counts calls to `operator new` while the ring is in use.

## Check your ring by hand

Take `N = 8`. Before you run anything, write down what each call returns: push the numbers 0 to 7, push 8, push 9, pop once, then push 100. Then run your code and compare. If the two differ, find out which invariant your code breaks.

## Common mistakes

- A ring that holds `N - 1` items because "full" was mixed up with "empty".
- A mask that is one short (`N` instead of `N - 1`).
- Resetting a counter to 0 when it reaches `N`. The counters must keep growing.
- A header such as `<optional>` or `<cstddef>` that works in your file but not in the test's, because the test includes `bus.hpp` first in a fresh file.

## How real systems do it

Real ring buffers are fixed in size and built once. The LMAX Disruptor paper (section 3.1, Memory Allocation) explains why the Disruptor allocates every slot up front: pre-allocated entries avoid garbage-collection problems in managed runtimes, and the entries are reused for the life of the instance. The trade-off is that a full ring has to be handled by the caller, either by waiting, dropping or growing, a choice that later stages of this course return to. Many real queues use a power-of-two size for exactly the reason in this stage: the slot is a cheap bit mask, not a division.

## Explain it back

Why can `head == tail` not mean both empty and full in your design? Why is the mask `i & (N - 1)` the same as `i % N` only for powers of two? Why do real systems such as the Disruptor choose a fixed size instead of growing like a `std::vector`?
