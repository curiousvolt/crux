## What you are building

A message bus passes small messages from one part of a program to another, very fast. Its first piece is a **queue**: items go in at one end and come out at the other, in the same order. This stage builds the queue that the whole course rests on, a **ring buffer**, in a file called `bus.hpp`.

Only one thread uses it in this stage. Everything goes in `namespace bus`.

## The idea

Start with the obvious queue: a `std::vector`. Taking an item from the front means every other item moves one place to the left. With 1000 items waiting, one pop moves 999 of them. A `std::deque` avoids that, but it asks the memory allocator for new blocks as it grows, which takes an unpredictable time. A message bus wants every call to take about the same short time.

A ring buffer does no moving and no allocating after it is built. It is a fixed array of `N` slots, used as a circle. Two counters track where you are:

- `tail` counts how many items were ever pushed. The next item goes in slot `tail`.
- `head` counts how many items were ever popped. The next item comes out of slot `head`.

The counters only go up. They are never reset. Then:

- the number of items inside is `tail - head`,
- the queue is empty when `tail - head` is 0,
- the queue is full when `tail - head` is `N`.

Because the counters keep growing but the array has only `N` slots, the slot for a counter value `i` is `i` modulo `N`, which means "the remainder after dividing by `N`". If `N` is a power of two (2, 4, 8, 16 and so on) the remainder is simply the lowest bits of `i`, and you can get it with a fast bit mask: `i & (N - 1)`. That is why this course always uses a power of two for `N`.

Why not wrap the counters back to 0 yourself? Then `head == tail` could mean empty or full, and you would need an extra flag. With counters that only grow, the difference tells the truth. They are `std::size_t`, an unsigned type, so after about 1.8e19 pushes they wrap to 0 by themselves, and `tail - head` is still right: with `head` at the largest value minus 1 and `tail` three further on, past the wrap, it is 3.

A worked example with `N = 8`. This is the real output of a finished ring:

```
push 0..7   -> true each time, size grows 1,2,...,8
push 8      -> false (full)
push 9      -> false (full)
pop         -> 0 (the first item in)
push 100    -> true (one slot is free again)
```

Slot 0 held item 0, and it is reused by the item with `tail` value 8, since 8 & 7 is 0.

On this machine one push plus one pop, on one thread, takes about 3.7 nanoseconds (billionths of a second). Your number will differ.

`std::optional<T>` holds either a `T` or nothing. `try_pop` returns it so that "empty" can be told apart from every real value.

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
2. `N` must be a power of two from 2 to 2^20 (1,048,576). Anything else must fail to compile, with `static_assert`. `std::has_single_bit(N)` from `<bit>` tells you if `N` is a power of two.
3. Items come out in the order they went in (first in, first out), also after the counters have gone around the circle many times.
4. After the constructor, `try_push` and `try_pop` must not allocate memory. Allocating in the constructor is fine.
5. Only one thread uses the ring in this stage.

A tip: a ring of 2^20 eight-byte items is 8 MB, too big for a local variable on a stack of a few megabytes. Keep the slots on the heap, for example in a `std::unique_ptr<T[]>` made in the constructor. This needs `T` to be default constructible and copyable, as numbers and small structs are.

`bus.hpp` must include every standard header it uses, because the test includes it first in a fresh file.

## How it is tested

The test writes a small program that does `#include "bus.hpp"`, compiles it in a temporary folder with your header, runs it, and reads what it prints. The command is:

```
g++ -std=c++20 -O2 -pthread -static -Wall -I <your folder> <file>.cpp -o <exe> -lws2_32
```

`-O2` turns on the optimizer. `-I` tells g++ to look for `bus.hpp` in your folder. Warnings are not failures, but a compile error is: the test shows the first 40 lines of compiler output. You can run the same command on a small program of your own. The compiler is `g++` from MSYS2 UCRT64, found on `PATH` or in `C:\msys64\ucrt64\bin`.

The test calls `try_push`, `try_pop`, `size()` and `capacity()` on rings of different sizes, including a ring of 2^20 items, and compares every answer with what a correct queue would give. Every failure tells you which call it made, with what, what was expected and what came back. The test only uses one thread in this stage.

## Common mistakes

- A ring that holds `N - 1` items because "full" was mixed up with "empty".
- Forgetting the `- 1` in the mask.
- Resetting a counter to 0 when it reaches `N`. Let it keep growing.
- Forgetting a header such as `<optional>` or `<cstddef>`. It may work in your file and fail in the test's.

## Explain it back

Why can `head == tail` not mean both empty and full in your design? Why is the mask `i & (N - 1)` the same as `i % N` only for powers of two? What happens to `tail - head` when `tail` wraps past the biggest `std::size_t`?
