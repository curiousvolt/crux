## What you are building

A language model is, in the end, a big file of numbers plus a little description of what the numbers mean. The model you will run in this course is Qwen3-0.6B in 8-bit form, stored as one file in the **GGUF** format (639 446 688 bytes). Before you can run anything, your program has to read that file.

In this stage you read only the front part of it: the header, the key-value list and the list of tensors. You do not read any weights yet. You add one command to `main.cpp`:

```
llm.exe info MODEL
```

It prints the whole header as plain text, one fact per line:

```
version 3
tensors 310
kvs 28
kv general.architecture string qwen3
kv qwen3.block_count u32 28
kv qwen3.rope.freq_base f32 1000000
kv tokenizer.ggml.tokens array string 151936
tensor output_norm.weight f32 1024 5951136
tensor blk.0.attn_q.weight q8_0 1024 2048 174608544
```

The first three lines give the format version, the number of tensors and the number of key-value pairs. Then comes one `kv` line per key, in file order, then one `tensor` line per tensor, in file order. Every later stage uses what you read here.

## The idea

A **tensor** is just a block of numbers with a shape. A vector is a tensor with one dimension, a matrix has two. The model's weights are 310 tensors: matrices for attention and for the feed-forward layers, vectors for normalisation, and one big matrix holding a row of numbers for each of the 151 936 tokens.

GGUF stores them like this, all numbers **little-endian** (the least significant byte comes first, as on your x86 computer):

1. A header.
2. The key-value pairs (the **metadata**): the model's settings and its tokenizer.
3. One description per tensor: name, shape, number format, position.
4. Padding with zero bytes up to a multiple of the **alignment**.
5. The tensor data itself.

### The header

The real file starts with these bytes:

```
47 47 55 46  03 00 00 00  36 01 00 00 00 00 00 00  1c 00 00 00 00 00 00 00
G  G  U  F   version 3    tensor count 0x136=310   kv count 0x1c=28
```

That is 4 magic bytes `GGUF`, a `u32` version, a `u64` tensor count and a `u64` key-value count. (`u32` means an unsigned 32-bit integer, `u64` an unsigned 64-bit one.)

### Strings

A string is a `u64` length and then that many bytes. There is no zero at the end. Right after the header comes the first key, `general.architecture`:

```
14 00 00 00 00 00 00 00   "general.architecture"   (length 20)
08 00 00 00               value type 8 = string
05 00 00 00 00 00 00 00   "qwen3"                  (length 5)
```

So one key-value pair is: a string (the key), a `u32` value type, then the value, whose layout depends on the type.

### Value types

| Code | Type | Size | Code | Type | Size |
|---|---|---|---|---|---|
| 0 | `u8` | 1 | 7 | `bool` | 1 |
| 1 | `i8` | 1 | 8 | `string` | 8 + length |
| 2 | `u16` | 2 | 9 | `array` | see below |
| 3 | `i16` | 2 | 10 | `u64` | 8 |
| 4 | `u32` | 4 | 11 | `i64` | 8 |
| 5 | `i32` | 4 | 12 | `f64` | 8 |
| 6 | `f32` | 4 | | | |

An **array** is a `u32` element type, a `u64` count, and then that many values of the element type, one after the other. The element type can be a string (the 151 936 token names are an array of strings), or even another array. To read an array you read each element the way you would read a single value of that type. A nested array is read the same way, one level down.

Two traps. A `u64` can be larger than 2^63, so read and print it as unsigned. A `bool` is one byte; print `true` for any nonzero byte.

### Tensor descriptions

After the last key-value pair come the tensor descriptions, in the same order as the data. Each one is:

```
name        string
n_dims      u32
dims        n_dims times u64
type        u32     (0 = f32, 1 = f16, 8 = q8_0)
offset      u64     (relative to the start of the data section)
```

Read `blk.0.attn_q.weight q8_0 1024 2048`: the first dimension, 1024, is the length of one **row**, and the second, 2048, is how many rows there are. Keep this order. A matrix times a vector later uses the 2048 rows, each a dot product with a vector of 1024 numbers.

### Alignment and the data start

The data section does not start right after the last description. It starts at the next multiple of the **alignment**. The alignment is 32 unless a key called `general.alignment` (a `u32`) says otherwise. If the descriptions end at byte 5 951 120, a multiple of 32 up is 5 951 136:

```
aligned = (end + alignment - 1) / alignment * alignment
```

In the real file the data section starts at byte 5 951 136, and the first tensor, `output_norm.weight`, has offset 0 inside it. The `info` command prints each tensor's **absolute** offset: the data start plus the offset stored in the file. That is why the first tensor line above ends in `5951136`.

The alignment key can appear anywhere in the key-value list, and it only matters after you have read all of them. The tests use alignments of 8, 64 and 256 to check this.

## Your task

Add `info` to `main.cpp`. Put the reading code in a header such as `gguf.hpp`, in `namespace llm`, and include it from `llm.hpp`: later stages reuse it. The starter `main.cpp` already parses the command line and sets binary mode; you fill in the command.

The output format is exact:

- `version V`, `tensors N`, `kvs N` first.
- `kv KEY TYPE VALUE` for each key, with `TYPE` from `u8 i8 u16 i16 u32 i32 f32 bool string array u64 i64 f64`.
- Integers in decimal. `true` or `false` for bools. Floats printed with C's `%.9g` (nine significant digits; `1000000` and `9.99999997e-07` are real examples from the model). A float32 key is converted to `double` for printing, which gives the same digits.
- Strings with a backslash, newline, carriage return and tab written as two characters: `\\`, `\n`, `\r`, `\t`. Everything else is copied as raw bytes. A real example is the chat template, which is one very long line.
- For an array, `TYPE` is `array` and `VALUE` is `ELEMTYPE LENGTH`, so the word `array` appears once: `kv tokenizer.ggml.tokens array string 151936`. The items are not printed, but keep string arrays and integer arrays in memory: stage 4 needs `tokenizer.ggml.tokens`, `tokenizer.ggml.token_type` and `tokenizer.ggml.merges`.
- `tensor NAME TYPE DIM... OFFSET` for each tensor, with `TYPE` one of `f32 f16 q8_0`.

How to read the file is your choice. Reading it all into a `std::vector<char>` works, but it is 639 MB. It is simpler and faster to read only what you need with `std::ifstream` (`seekg`/`read`), or to memory-map the file (`mmap` on Linux and macOS; `CreateFileMapping` and `MapViewOfFile` from `<windows.h>` on Windows, which work in the static g++ build). From stage 9 on the whole model is used for every token, and a memory map lets the operating system keep it in memory without a copy. Whichever you choose, check that you do not read past the end.

Reading a number from bytes: `std::memcpy(&value, bytes, sizeof value)` is the safe way. A cast of a `char*` to `std::uint32_t*` can crash on a misaligned address.

## How it is tested

The first time any stage runs, the test downloads the model from Hugging Face and llama.cpp release b13171 from GitHub into `~/.crux/vendor`. The files are pinned and checked by SHA-256, so this happens once.

The test compiles your `main.cpp` with

```
g++ -std=c++20 -O2 -march=native -pthread -static -Wall -I <your folder> main.cpp -o .build/llm.exe
```

A compile error is a normal failure; warnings are not. Then it runs `llm.exe info` on three small synthetic GGUF files it writes itself, with alignments 32, 8 or 64, and 256, and on the real model. The synthetic files hold every value type, empty strings, strings with newlines, tabs, backslashes and non-ASCII text, a `u64` above 2^63, a negative `i64`, arrays of strings, an empty array and an array of arrays, and some tensors of all three types. Your output must equal the expected text line by line. Trailing spaces are ignored. The first wrong line is shown with the expected and the actual text.

## Common mistakes

- Reading `u64` values as signed, so the big `toy.big` value prints as a negative number.
- Using alignment 32 always. Read `general.alignment` if it is there.
- Forgetting that nested arrays must be read, not skipped by guessing their size. Reading an array of arrays correctly is the only way to find where the next key starts.
- Printing floats with `std::cout`'s default precision or with `%f`. Use `%.9g`.
- Not escaping strings, so a newline inside the chat template breaks the line format. Not leaving other bytes alone.
- Printing the tensor's offset from the file instead of the absolute one.
- Reversing the dimensions. Print them in file order.

## How real engines do it

llama.cpp reads the same header and key-value list first, so it knows the size and place of every tensor before it reads any weight. By default it maps the whole file into memory with `mmap`, so the operating system loads weight pages only when they are used, and the pages stay shared with the file cache. The price is that the file must stay in place while the model is loaded. A read into a buffer is simpler and does not depend on the file, but it copies 639 MB and waits for the copy to finish first.

## Explain it back

Why can a reader not jump straight to the thousandth key without reading the ones before it? What are the data section's start position and the alignment, and why must you read all keys before you know the start? In `tensor blk.0.attn_q.weight q8_0 1024 2048 174608544`, which number is the row length and what is `174608544`? Why does a `u64` need an unsigned printing function?

Which would you choose for a chat program that runs for hours: mapping the file or reading it into a buffer? What does each choice cost in memory and at startup?
