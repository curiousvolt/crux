## What you are building

A transformer layer is made of a handful of small numeric operations. Here you write all the small ones, plus the one big one that does nearly all the work, the matrix-vector product. These are called **kernels**: short loops over arrays of numbers. This stage has no command line. Your functions live in `namespace llm`, in a header such as `kernels.hpp` that `llm.hpp` includes, and the test calls them directly.

```cpp
namespace llm {
struct BlockQ8_0 { std::uint16_t d; std::int8_t qs[32]; };   // 34 bytes, from stage 2
float half_to_float(std::uint16_t h);                         // from stage 2
void  rmsnorm(float* out, const float* x, const float* w, int n, float eps);
void  softmax(float* x, int n);
float silu(float x);
void  rope(float* x, int head_dim, int pos, float theta);
void  matvec(float* out, const BlockQ8_0* w, const float* x, int rows, int cols);
}
```

`BlockQ8_0` and `half_to_float` come from stage 2: keep them under these exact names. If your header from stage 2 already has them, the new functions are the other five: `silu`, `rmsnorm`, `softmax`, `rope` and `matvec`.

## The idea

You do not need the transformer paper to write these. Each kernel is a short formula. Stage 8 uses them for attention, and stage 9 combines them into the model.

### RMSNorm

The numbers in a layer can grow large or tiny. **RMSNorm** (root mean square normalisation) rescales a vector so that its typical size is 1, then multiplies each element by a learned weight:

The scale is 1 divided by the square root of (the mean of the squares of the values of `x`, plus `eps`). Each output is `out[k] = x[k] * scale * w[k]`.

`eps` is a tiny number (the model uses `1e-6`) that keeps you from dividing by zero. Worked example with `x = [3, 4]`, `w = [1, 1]` and `eps = 0`: the mean of the squares is `(9 + 16) / 2 = 12.5`, its square root is `3.5355`, so the result is `[0.8485, 1.1314]`. The function is allowed to be called with `out == x` (in place), so compute `scale` completely before you write anything. The paper is "Root Mean Square Layer Normalization" (Zhang and Sennrich); you do not need to read it to write this.

### Softmax

**Softmax** turns any list of numbers into probabilities: positive, adding up to 1, bigger input means bigger share. `softmax(x)[k] = exp(x[k]) / sum of exp(x[j])`. For `[1, 2, 3]` this gives `[0.0900, 0.2447, 0.6652]`.

The trap is size. `exp(1000)` is infinity in a `float`, and infinity divided by infinity is `NaN`. But the result does not change if you subtract the same number from every input, because it cancels in the fraction. So subtract the largest value first. Then the largest term is `exp(0) = 1` and nothing overflows. The test feeds numbers between 990 and 1010, and between -1010 and -990, to catch a missing subtraction. Adding up in `double` is a good habit.

### SiLU

`silu(x) = x / (1 + exp(-x))`. It is a smooth curve that is close to 0 for negative `x` and close to `x` for positive `x`. `silu(1) = 0.7311`, `silu(2) = 1.7616`, `silu(-20) = -4.1e-8`. For very negative `x`, `exp(-x)` is infinity in a `float` and `x / inf` is a harmless `-0`, so no special case is needed.

### Rotary position embedding

The model must know where in the text each token is. **Rotary embedding** (RoPE, from the RoFormer paper) does this by *rotating* pairs of numbers inside the query and key vectors by an angle that depends on the position `pos`.

A vector of `head_dim` numbers (128 in this model) is treated as `head_dim / 2` pairs. In the layout Qwen uses (called NeoX pairing), element `k` is paired with element `k + head_dim/2`, not with its neighbour. For each `k` from 0 to `head_dim/2 - 1`, the angle is `pos` times `theta` to the power of `(-2k / head_dim)`. Compute the angle, and the cosine and sine, in `double`. Then rotate the pair `(a, b)` = `(x[k], x[k + head_dim/2])` by that angle.

This is the usual rotation of a point `(a, b)` by `angle`. Pair 0 turns fastest (`freq = 1`), the last pair turns very slowly. Small example: `head_dim = 4`, `theta = 10000`, `pos = 1`. The pairs are `(x[0], x[2])` with `freq = 1`, and `(x[1], x[3])` with `freq = 0.01`. Take `x = [1, 0, 0, 0]`: pair 0 is `(1, 0)`, rotated by 1 radian, which gives `(cos 1, sin 1) = (0.5403, 0.8415)`. The result is `[0.5403, 0, 0.8415, 0]`. At `pos = 0` the angle is 0 and nothing changes.

Use `double` for the angle (`pos * freq`) and for `cos` and `sin`: with `pos` of several thousand, a `float` loses the small digits of the angle. The test uses positions up to 4000 and `theta = 1e6`. The wrong pairing (neighbours, as in some other models) fails every test but position 0.

### The matrix-vector product, and Q8_0

`matvec` computes `out[r] = sum over c of W[r][c] * x[c]`, for `r` in `0..rows-1`. `W` is stored as Q8_0 blocks (stage 2): row `r` is `cols / 32` blocks starting at `w + r * (cols / 32)`. Weight `c` of row `r` is `d * qs[i]` for block `b = c / 32`, `i = c % 32`. So a block's contribution is the block's scale `d` times the sum, over the 32 values of the block, of each `qs[i]` times `x[b*32 + i]`.

You multiply the scale only once per block, outside the sum of 32 products. That is the plain float version, and it is correct.

Now the part that makes it fast later. llama.cpp does not multiply `x` as floats. It first rounds `x` to 8 bits too, block by block:

Each block of 32 values of `x` gets its own scale `d_x = amax / 127`, where `amax` is the largest absolute value in that block. Each value becomes the nearest integer `q[i]` to `x[i] / d_x`, which lies between -127 and 127. Then the row multiplies integers, `d_w * d_x * (qs_w[0]*q[0] + ... + qs_w[31]*q[31])`, and then multiplies integers: `d_w * d_x * (qs_w[0]*q[0] + ... + qs_w[31]*q[31])`. Integer multiplication is much cheaper, and in stage 7 the processor does 32 of them in one instruction. The price is rounding: each `x[i]` is wrong by at most `d_x / 2 = amax / 254`.

The test allows for it. For each row, the allowed error is

```
sum over blocks of  amax_block * (1/254 + 1/1000) * (sum of |w| in the block)
  + 1e-5 * (sum of |w[c] * x[c]| over the row)  +  1e-6
```

The first term is what the 8-bit rounding of `x` can cause, plus a little slack. The second term is room for ordinary float rounding. So the exact float version passes, and the 8-bit version passes. You may write either now. Stage 6 does not need the 8-bit version. Stage 7 needs it, so you can write it now or at that point.

For scale: one token through the 28 layers needs 196 matrix products of this kind (7 per layer) and one for the output, 151 936 rows by 1024. On a Ryzen 7 7840HS (8 cores), a plain one-thread float `matvec` takes about 1.4 seconds for one token's worth, which is 0.7 tokens per second. Doing the multiplications in integers per block makes it about 0.46 seconds, still plain C++. The next two stages fix the rest.

## Your task

Write the five functions with the exact signatures above. Notes:

- `half_to_float` must be right for every bit pattern: zeros, subnormals, infinities (`0x7C00`, `0xFC00`).
- `softmax` must work for `n = 1`, and for any size at least 1.
- `rmsnorm` must allow `out == x`.
- `matvec`'s `rows` and `cols` are plain `int`, and `cols` is a multiple of 32. Do not assume anything about alignment of `w` or `x`.
- Do not use any library but the standard one.

## How it is tested

The test builds a small program that includes `llm.hpp` and calls your functions, and compiles it with the same flags as before (`-std=c++20 -O2 -march=native -pthread -static -Wall -I <your folder>`). It then checks, with its own float64 Python numbers:

- `half_to_float`: 11 chosen bit patterns (including `0x0001`, `0x03FF`, `0x0400`, `0x7C00`, `0xFC00`) and 20 random ones. The result must equal the exact value.
- `silu`: 9 inputs from `-100` to `20`, error at most `1e-6 + 1e-5 * |value|`.
- `rmsnorm`: sizes 8, 1024, 128 and 64, with different input sizes and `eps`, each twice (separate output, and `out == x`). The error is at most `1e-4` times the largest output.
- `softmax`: sizes 1, 5, 16 and 300, including numbers between 990 and 1010 and between -1010 and -990. Error at most `1e-6` for each element.
- `rope`: head dimensions 8, 128 and 64, positions 0 to 4000, `theta` 10000 or 1e6. Error at most `2e-3` per element.
- `matvec`: shapes 1x32, 3x64, 17x256, 64x1024 and 5x3072, with random scales (including 0 and a negative one) and random inputs of different sizes. The error limit is the formula above.

A failure names the function and the case, and shows your numbers. A crash (an index outside an array) is reported with the exit code.

## Common mistakes

- Subnormal half floats (stage 2's lesson) giving the wrong value, found now through `0x0001` and `0x03FF`.
- No maximum subtracted in `softmax`: `NaN` for inputs near 1000.
- Writing into `out` before `rmsnorm` has finished adding up `x`, which breaks the in-place call.
- Putting the `+ eps` outside the square root, or dividing by `n` after the square root.
- RoPE with neighbouring pairs `(2k, 2k+1)` instead of `(k, k + head_dim/2)`.
- Computing the RoPE angle in `float`, so large positions drift.
- In `matvec`, using the raw 16 bits of `d` as a number instead of converting it with `half_to_float`, or applying one block's scale to another block.
- Stepping through the blocks of a row with the wrong stride: row `r` starts at `w + r * (cols / 32)`.

## How real engines do it

Real engines compute these same kernels, but with extra care for speed. llama.cpp also rounds the input to 8 bits per block for its quantized weight types, as you do. The trade-off is that a fused kernel is harder to read and to test one piece at a time, which is why the course tests each kernel alone.

## Explain it back

Why does softmax give the same answer when you subtract the maximum, and why does the first version break on large numbers? Which element is paired with element 5 in a 128-wide RoPE, and why does position 0 leave the vector unchanged? In `matvec`, why does the scale `d` go outside the sum of 32 products? How much can rounding `x` to 8 bits change one term, and where in the test's formula does that appear?

Why does softmax subtract the largest value first, and why does that not change the answer? Which step in this stage would you fuse with another step if you cared most about speed?
