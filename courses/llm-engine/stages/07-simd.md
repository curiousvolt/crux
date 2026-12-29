## What you are building

Your `matvec` is correct and it uses all the cores. It is still slow, because each step handles one number. In this stage you change how it calculates, in two ways, and the same function gets many times faster (the table below shows by how much, on one machine):

1. **Round the input to 8 bits** once per call, so that the weights and the input are both small integers, and the multiplications are integer multiplications.
2. **Multiply 32 numbers per instruction** with **SIMD** instructions (AVX2).

You change only the inside of `matvec` (and `half_to_float`, if you like). The signature stays, and the stage 5 and stage 6 tests must still pass.

The pass mark is a speed comparison with a real program. With as many threads as your computer has physical cores (at most 8), one token's worth of your `matvec` calls (the 196 layer matrices and the 151 936-row output matrix) must run at **at least 0.5 times llama.cpp's speed for a whole token**.

## The idea

### Where we are

All numbers are from a Ryzen 7 7840HS laptop with 8 cores. One token's worth of `matvec` is about 0.63 GB of weights to read and about 600 million multiply-adds.

| Version | Time per token | Tokens per second |
|---|---|---|
| Plain float, 1 thread | 1.4 s | 0.7 |
| Integer maths per block of 32, plain C++, 1 thread | 0.46 s | 2.2 |
| Integer maths with AVX2, 8 threads (the reference) | about 17 ms | about 60 |
| llama.cpp b13171 decoding a whole token, 8 threads | about 15 ms | about 58 to 67 |

The reference engine's `matvec` alone runs at about 60 tokens per second on a quiet machine, which is 0.9 times llama.cpp, so the 0.5 mark leaves room for a slower first version and for a busy machine (with other programs running, the same code measured 0.7). But 60 tokens per second times 0.63 GB is about 38 GB of weights read per second, which is near what this machine's memory can give. This is the memory limit from stage 6. Past it, no code gets faster.

### Step 1: round x to 8 bits, once

The weights are 8-bit integers with one scale per block of 32. If `x` is also 8-bit integers with a scale per block of 32, then a block's dot product is

```
isum = qs_w[0]*q_x[0] + ... + qs_w[31]*q_x[31]     // integers
contribution = d_w * d_x * isum                    // two scales, one float multiply
```

You round `x` this way, per block of 32. The scale is `amax / 127`, where `amax` is the largest absolute value in the block, and each value becomes the nearest integer to `x[i] / scale`. That integer is at most 127 in absolute value. If `amax` is 0, all values are 0.

Round **once per `matvec` call**, before the row loop, into a small array of blocks (`cols / 32` of them, each a float scale and 32 bytes). Not once per row! There are 1024 or more rows, and each would repeat the same work. The array is the same for every row, so all threads can read it. Write it before `parallel_for`.

`q` is at most 127 in absolute value, never `-128`. That matters in step 3.

Do it first in plain C++ and run the stage 5 test. The error of this rounding is what that test's formula allows. A 32-product integer sum is at most `128 * 127 * 32`, about 520 000, so an `int` never overflows.

### Step 2: SIMD, the idea

A modern processor has wide **registers**. An AVX2 register is 256 bits wide, in C++ the type `__m256i`, and holds 32 bytes. A SIMD (single instruction, multiple data) instruction applies one operation to all 32 bytes at once. Header: `#include <immintrin.h>`. Your test is compiled with `-march=native`, which switches on the instruction sets your processor has, and defines `__AVX2__`, `__FMA__` and `__F16C__` if they exist. Write `#ifdef __AVX2__` around the SIMD code and keep your plain loop in the `#else`.

Load 32 bytes from memory: `_mm256_loadu_si256((const __m256i*)ptr)`. The `u` is for **unaligned**: block `b` of a row starts at byte `34 * b` of the row, and its 32 values start 2 bytes later. Those addresses are not multiples of 32 in general, so you must use this load.

### Step 3: the multiply trick

You want `sum of w[i] * x[i]` for 32 signed bytes. The AVX2 instruction that does bytes is

```
_mm256_maddubs_epi16(a, b)
```

For each of 16 pairs of neighbouring bytes, it computes `a[2j] * b[2j] + a[2j+1] * b[2j+1]` and stores a 16-bit result. But it treats `a` as **unsigned** bytes and `b` as **signed** ones. Our `w` and `x` are both signed. The fix is a small trick that llama.cpp uses:

- `a = _mm256_sign_epi8(w, w)` is `|w|`, the absolute value of every byte. As an unsigned byte it is fine; even `-128` becomes `128`.
- `b = _mm256_sign_epi8(x, w)` is `x` with its sign flipped wherever `w` is negative (and `0` where `w` is zero).

So `|w| * (x with w's sign) = w * x`. Check it on four numbers: `w = [-3, 5, 0, 2]`, `x = [10, -4, 7, 6]`. Then `|w| = [3, 5, 0, 2]` and the signed `x` is `[-10, -4, 0, 6]`. The pair sums are `3*(-10) + 5*(-4) = -50` and `0*0 + 2*6 = 12`. The true dot product is `-30 - 20 + 0 + 12 = -38`, and `-50 + 12 = -38`.

Can the 16-bit pair sum overflow? The largest is `128 * 127 + 128 * 127 = 32 512`, below 32 767. That is why `x` was rounded to at most 127 and not 128.

Use `_mm256_sign_epi8(w, w)` to get `|w|`, and `_mm256_sign_epi8(x, w)` to move the sign of `w` onto `x`. Then `_mm256_maddubs_epi16` on those two vectors gives 16 sums of two products, as 16-bit numbers.

Next, add neighbouring 16-bit sums into 32-bit integers with `_mm256_madd_epi16` against a vector of ones, and convert the eight integers to floats. Multiply them by the combined scale `d_w * d_x` of the block, and add them into a float accumulator. At the end, add up the eight lanes into one float. That float is `out[r]`.

### Step 4: half to float in one instruction

Each block needs its scale `d_w` as a float. With the F16C instruction set, `_cvtsh_ss(h)` turns one 16-bit half into a float in one instruction, replacing your bit shuffling from stage 2. Guard it with `#ifdef __F16C__` and keep your own function as the fallback.

### Why it works out

Per block, the whole 32-product dot product costs about 8 instructions. A plain loop needs 32 multiplies and 32 adds. And the data needed is only 34 + 36 bytes. With the arithmetic cheap, the cores finish blocks as quickly as memory delivers them. That is the limit in the table above.

### Why compare with llama.cpp, and why with a whole token?

The test cannot run a full model yet (that comes later), but it must say whether your arithmetic is fast enough. llama.cpp's `llama-bench -p 0 -n 64` reports how many tokens per second it generates, which includes attention, normalisation and everything else, but is dominated by the same matrix products. Your 197 `matvec` calls take most of the time of a whole token. Requiring 0.5 times its speed is a fair mark for matvec alone. In stage 14 the whole engine is compared again at 0.4.

One caution: **ratios depend on the machine.** llama.cpp checks which instruction sets the processor has and picks its own kernels. On the 7840HS it uses AVX-512, which handles twice the width of AVX2. On a processor without AVX-512, such as many Intel laptops, it uses AVX2 like you, and the ratio gets closer to 1. A slower memory system lowers both numbers, and the limit set by memory shrinks the difference between good and very good code.

## Your task

1. Round `x` to 8-bit blocks once per `matvec`, before the parallel loop.
2. Compute each row's dot product with 8-bit integers, with the AVX2 trick above, under `#ifdef __AVX2__`. Keep a plain integer loop as the fallback.
3. Use `_cvtsh_ss` for the scales under `#ifdef __F16C__`.
4. Keep threads from stage 6. Run the stage 5 and 6 tests again.

Optional: use two or four accumulators in the block loop so that the processor can overlap work, or process 2 rows at once.

## How it is tested

The test compiles the same timing program as in stage 6 with the usual flags (`-O2 -march=native`) and does:

1. `threads = min(8, physical cores)`. A warm-up run of your `matvec` and of `llama-bench`.
2. Five rounds. In each round, your program runs one token's worth of matvec 9 times (the median time gives your tokens per second), and `llama-bench -p 0 -n 64 -t threads` (repeated 3 times) gives llama.cpp's tokens per second. Who goes first alternates between rounds, so that a busy moment on the machine hits both.
3. Each round gives a ratio `yours / llama.cpp`. The median of the 5 ratios must be at least 0.5.

The message prints each round's numbers. The test needs llama.cpp's binary, which was downloaded and checked on first use. Set `CRUX_SKIP_TIMING=1` to run only your side and skip the comparison.

## Common mistakes

- Rounding `x` inside the row loop, once per row. This alone makes the code several times slower.
- Using aligned loads (`_mm256_load_si256`). The data are not 32-byte aligned and the program crashes.
- Forgetting `#ifdef __AVX2__`, so the code does not compile on a computer without it; or having no fallback.
- Rounding `x` into `-128..127` instead of `-127..127`, so `maddubs` can overflow.
- Using `maddubs` on two signed vectors without the sign trick. It treats its first operand as unsigned and gives wrong results for negative weights.
- Forgetting `madd_epi16`, or adding the 16-bit sums in 16 bits.
- Multiplying by the weight scale but not the input scale, or reading the scale `d` as an integer.
- Timing with `-O0` or with a debugger attached. The test uses `-O2`.
- Checking speed while the laptop is on battery or hot. Plug in, close other programs.

## How real engines do it

llama.cpp has separate CPU kernels for several instruction sets, and wider ones such as AVX-512 handle more values per instruction than your AVX2 code, so the ratio to llama.cpp depends on the machine. Your code and llama.cpp both round the input to 8 bits, because that rounding is what makes integer arithmetic possible. The trade-off is that every kernel is written for one instruction set, so a portable engine carries several copies of the same loop.

## Explain it back

Why is it much cheaper to round `x` once per call than per row? What does `_mm256_sign_epi8(w, w)` give, and why does `maddubs` need it? Why must `x` be limited to 127? How many products does one `_mm256_maddubs_epi16` add into each 16-bit result, and one `_mm256_madd_epi16` after it? Why does the test compare with llama.cpp's speed on your machine, and why may your ratio be bigger or smaller than the one on the 7840HS?

Why is the speed of a fast matrix product, on the whole model, limited by memory and not by arithmetic? What would you change first if your ratio to llama.cpp were lower on a processor without AVX-512?
