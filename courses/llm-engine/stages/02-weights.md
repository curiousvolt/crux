## What you are building

Stage 1 told you where every tensor lives. Now you read one. You add a command:

```
llm.exe row MODEL TENSOR R
```

It prints the `R`-th row of the tensor `TENSOR` as floats, one per line, written with `%.9g`. A row is `dims[0]` values. For a one-dimensional tensor, `R` is 0. The tensor may be stored in three ways, and your program must handle all of them:

- `f32`: plain 32-bit floats.
- `f16`: 16-bit **half floats**, which you convert to 32-bit floats.
- `q8_0`: 8-bit **blocks** with a scale, which you expand to floats.

The values you print must be the exact float32 numbers, not close ones. Everything the model does later starts from these numbers.

## The idea

### Why not store everything as f32?

Qwen3-0.6B has about 600 million weights. As f32 that is 2.4 GB. In the 8-bit form it is 639 MB. Reading less memory is also what makes the model fast, as you will see in stages 6 and 7. The price is that the weights are slightly rounded. The small vectors (the normalisation weights) stay `f32` because they are tiny and rounding them would hurt.

### Half floats

A half float is a 16-bit number: 1 sign bit, 5 exponent bits, 10 fraction bits.

```
bit 15      bits 14..10      bits 9..0
sign        exponent e       fraction f
```

The value depends on `e`:

| Exponent field `e` | Meaning | Value |
|---|---|---|
| 1 to 30 | normal number | `(-1)^sign * 2^(e-15) * (1 + f/1024)` |
| 0, `f` = 0 | zero | `+0` or `-0` |
| 0, `f` > 0 | **subnormal** | `(-1)^sign * 2^-14 * (f/1024)` |
| 31, `f` = 0 | infinity | `+inf` or `-inf` |
| 31, `f` > 0 | not a number | NaN |

Worked examples:

| Bits | Fields | Value |
|---|---|---|
| `0x3C00` | e=15, f=0 | `2^0 * 1.0 = 1.0` |
| `0xC000` | sign 1, e=16, f=0 | `-2^1 = -2.0` |
| `0x7BFF` | e=30, f=1023 | `2^15 * 1.999 = 65504`, the largest half |
| `0x0400` | e=1, f=0 | `2^-14 = 0.000061035` |
| `0x03FF` | e=0, f=1023 | `2^-14 * 1023/1024 = 0.000060976` |
| `0x0001` | e=0, f=1 | `2^-14 / 1024 = 2^-24 = 5.96e-8`, the smallest positive half |

The first row of the Q8_0 weights of the real model has the scale bytes `9f 13`, which is `0x139F` (little-endian). Here e=4 and f=927, so the value is `2^(4-15) * (1 + 927/1024) = 0.00093031`.

**Subnormals** are the case people forget. When `e` is 0 the leading `1 +` disappears, and the exponent stays fixed at `-14` instead of `-15`. There is no hidden leading one. Without this rule, tiny values would be wrong, and `0x03FF` and `0x0400` would not be neighbours. Write the conversion yourself, and check it against the table above. Subnormal values and normal values must both come out right.

Both are exact in float32, because every half value fits. Infinity and NaN are `e == 31`. You may instead build the float32 bit pattern by shifting bits; either way is fine. Later (stage 7) a processor instruction does the whole conversion. For now, write it by hand: it is short, and it is the best way to understand the format.

You will put this function in `namespace llm` under exactly this name, because the stage 5 test calls it:

```cpp
float half_to_float(std::uint16_t h);
```

### Q8_0 blocks

Q8_0 stores a row of weights in **blocks of 32**. Each block holds:

```
2 bytes   d      a half float: the scale
32 bytes  qs     32 signed 8-bit integers, -128 to 127
```

That is 34 bytes for 32 weights. The weight number `i` of the block is `d * qs[i]`. Real example, the first block of `token_embd.weight`:

```
9f 13 | f6 24 b0 ed f9 f0 ...
d = 0x139F = 0.00093031     qs = -10, 36, -80, -19, -7, -16, ...
weights: -0.0093031, 0.033491, -0.074425, ...
```

and indeed `llm.exe row MODEL token_embd.weight 0` starts with `-0.00930309296` and `0.0334911346`.

In C++, make a struct named `BlockQ8_0` with a `std::uint16_t` field `d` and an array of 32 `std::int8_t` values `qs`. Its size must be 34 bytes, so add a `static_assert` that checks it.

A row of `n` weights has `n / 32` blocks, so it takes `n / 32 * 34` bytes. The row length is always a multiple of 32.

### Finding row R

With the `tensor` lines from stage 1, the bytes of a tensor start at its absolute offset. The bytes of one row are:

| Type | Bytes per row of n values |
|---|---|
| `f32` | `n * 4` |
| `f16` | `n * 2` |
| `q8_0` | `n / 32 * 34` |

Row `R` starts at `offset + R * bytes_per_row`. Take `n = dims[0]`. The number of rows is the product of all the other dimensions. In this model the tensors are one- or two-dimensional.

The product `d * qs[i]`, with `d` a float and `qs[i]` an integer, is exact in float32, because `d` has 11 significant bits and `qs[i]` has 8. So you cannot round it wrongly if you multiply in `float`.

### Printing

Print each value with `%.9g`. Nine significant digits are enough to recover any float32 exactly. An infinity is printed by `printf` as `inf` or `-inf` with the MSYS2 compiler the course uses. The test reads your lines with Python's `float()`, which accepts both.

## Your task

1. In your header from stage 1, define `BlockQ8_0` and `half_to_float` in `namespace llm`.
2. Write a function that finds a tensor by name and returns the floats of one row.
3. Add the `row` command to `main.cpp`. Print one value per line. For an unknown tensor name or a row that does not exist, print a message to stderr and return a nonzero exit code.

Do not convert the whole tensor: `token_embd.weight` has 155 million values.

## How it is tested

The test compiles `main.cpp` with the same `g++` command as in stage 1 and runs `llm.exe row` on a small synthetic file and on the real model. Each printed value is parsed by Python, rounded to float32 and compared to the expected float32 value exactly.

- Synthetic file: a 1-D `f32` tensor of 100 values (including `0.0`, `-0.0`, `1e-30` and `-3.4e38`); an `f16` tensor of two rows of 32 half floats that include both zeros, subnormals (`0x0001`, `0x03FF`, `0x8001`), `0x0400`, large values and both infinities; and a `q8_0` tensor of three rows of four blocks, with scales that include zero, a negative scale and the subnormal half `0x0001`.
- The real model: a random row of `token_embd.weight`, the 1-D `output_norm.weight`, a row of a random layer's `ffn_down.weight` and `attn_q.weight`, and a layer's `attn_k_norm.weight`.

A wrong value shows the expected and your text. Too few or too many lines are failures too.

## Common mistakes

- Treating the subnormal case like the normal one, which gives a value twice as big or a wrong exponent for `e == 0`.
- Reading the scale as an integer or as `bf16`, a different 16-bit format whose exponent has 8 bits.
- Taking the row start from `R * dims[0] * 34`. A Q8_0 row is `dims[0] / 32 * 34` bytes.
- Using the f16 byte order the wrong way round. The scale `9f 13` is `0x139F` because the file is little-endian.
- Casting a `char*` into a `float*` at an odd address. Use `memcpy`.
- Printing with `%f` or with default `cout` precision instead of `%.9g`.
- Reading `dims` the wrong way round: the first dimension is the row length.

## How real engines do it

The Q8_0 format in this model file uses the 34-byte block you read: a half-float scale followed by 32 signed bytes. Real code reads the scale with the same half-float rules you just wrote. Smaller formats, such as 4-bit blocks, roughly halve the memory read again, but each weight is rounded more coarsely. That trade-off between memory traffic and accuracy is what the later stages measure.

## Explain it back

Why does a half float need a special rule when the exponent field is zero, and what does that rule do to `0x03FF`? How many bytes is a block of Q8_0, and how many does a row of 3072 weights take? What is the value of weight 5 of a block with scale `0x139F` and `qs[5] = -16`? Why can you multiply `d * qs[i]` in float32 without any rounding error?

If a format stores 4 bits per weight instead of 8, what would you expect to happen to the memory read per token, and to the rounding error of each weight?
