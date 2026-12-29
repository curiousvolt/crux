## What you are building

So far the engine is correct. In this last stage you make it fast where it is slow, and you measure it against the real thing. Two changes:

1. **Batched prefill.** Until now the prompt went through the model one token at a time. You change `forward` so that it takes all the tokens of the prompt together and runs them through each layer as one batch.
2. **A benchmark command**:

```
llm.exe bench MODEL
```

It prints two lines:

```
prefill_tok_s 89.89
decode_tok_s 34.15
```

`prefill_tok_s` is how many tokens per second the model reads when given a 128-token prompt in **one batch**. `decode_tok_s` is how many tokens per second it generates, measured over 64 tokens that follow that prompt.

The test compares both numbers, on your machine, with `llama-bench` from llama.cpp.

## The idea

### Two different jobs

Generating a text has two phases, and they are limited by different things.

**Decode** is one new token at a time. Every matrix product is a matrix times **one** vector. To compute it, the processor must read every weight of the model from memory once, and use each weight in one multiply-add. The file is 639 MB, so each token needs about 0.6 GB read. At 34 tokens per second that is about 20 GB per second, which is a large part of what laptop memory can deliver. The arithmetic units mostly wait. Decode is **memory-bound**: the speed is set by how fast weights move from memory, not by how fast the cores calculate.

**Prefill** is reading the prompt, many tokens at once. The tokens do not depend on each other for the matrix products (only attention looks across tokens). So if you have 128 tokens, you can read each weight **once** and use it for all 128 of them. The same 0.6 GB now supports 128 times as much arithmetic. Now the cores are the limit: prefill is **compute-bound**.

The simplest way to see the saving is as two loop orders for the matrix products `out[t][r] = dot(W[r], x[t])`:

```
token by token:   for t in tokens:        for r in rows:  ...  // every row read once per token
batched:          for r in rows:          for t in tokens: ...  // every row read once in total
```

With 128 tokens, the left loop moves 128 times the weights of the right one. Only the order is different; the results are the same.

### Tiling

Going all the way to the batched order has its own problem. For one weight row you now loop over 128 input vectors, and each is 1 KB or more. They no longer fit in the small fast L1 cache, so you swap one memory problem for another. The cure is **tiling**: work on small blocks that fit in the caches.

- **Tokens, 4 at a time.** Load one block of a weight row into registers, and use it against 4 tokens' inputs before loading the next block. The weight is loaded once and used 4 times, and four sets of accumulators keep the multiply units busy. (The `dot_q8_x4` kind of kernel: one row, four inputs, four results.)
- **Rows, in small groups.** Take, say, 16 rows of the weight (about 17 KB for a 1024-wide matrix) and run all token groups over them before moving on. Those 16 rows stay in cache while the 128 tokens go by, so main memory delivers them once.
- **Threads** share the row groups, as in stage 6. Each thread then owns a part of the weights.

The inputs are rounded to 8 bits as before. Do that once per token and matrix, not once per row.

The four-token kernel loads each block of a weight row once, and uses it for all four token inputs, with one float accumulator per token. For each block, use the same steps as in stage 7 for each token's block. At the end, add up each accumulator into that token's output.

Keep the order of the additions the same as in your single-token `dot_q8`: the same blocks in the same order into one accumulator, and the same final sum. Then a token gives exactly the same numbers in a batch as alone. Changing the order of float additions changes each sum by about one part in ten million. That is harmless in itself, but it can flip a very close call between two tokens. Stage 11 compares your `generate` (one token at a time) with your `logits` (a batch), so keep the order the same.

### What else changes in a batch

- **Positions.** Token `j` of the batch is at position `pos + j`. Rotate with that.
- **The cache first, then attention.** Write the keys and values of **all** the batch tokens into the cache, and then compute attention. Token `j` attends to positions `0 .. pos + j` only. This is the causal mask: it must not see the tokens after it in the batch. You can call your stage 8 function with `n_tokens = pos + j + 1` for each token, and let threads share the (token, head) pairs.
- **The guesses of stage 11** now run as a batch as well. Time a long answer with and without `--guess 0`.
- **Logits only where needed.** The output matrix is 151 936 rows, about a quarter of all the arithmetic in the model. In prefill you need the logits of the last token only (and for the benchmark, none). Do not compute 128 of them.

Batched code is a place for subtle bugs: a wrong position or a mask that lets a token see the future still gives plausible text. So run the earlier tests again after you change `forward`. Stages 9, 10 and 11 check exactly this, for hidden states, logits and text against llama.cpp.

### Real numbers, and why they depend on the machine

These were measured on a Ryzen 7 7840HS laptop with 8 threads, llama.cpp release b13171 (CPU only):

| | prefill (128 tokens) | decode (64 tokens) |
|---|---|---|
| llama.cpp | about 270 tokens/s | about 58 to 65 tokens/s |
| the reference solution | about 75 to 100 | about 33 to 43 |
| the reference, prefill token by token | about 35 | |

Token by token, prefill is no faster than decode, because it is the same memory-bound loop run once per prompt token: about 0.13 of llama.cpp's speed. Batching and tiling make the reference 2 to 3 times faster in prefill, about 0.3 to 0.35 of llama.cpp. Decode gets about 0.5 to 0.65 of llama.cpp. llama.cpp is hand-tuned over years by many people, and you are not asked to match it.

The test asks for **at least 0.4** of llama.cpp's decode speed and **at least 0.2** of its prefill speed. On the laptop above that is about 25 and 55 tokens per second.

These ratios depend on the processor. llama.cpp checks what instructions the CPU has and picks its kernels: on this Ryzen it uses **AVX-512**, a wider instruction set than the **AVX2** your engine uses. On a processor without AVX-512 llama.cpp also uses AVX2, and the ratios will be different, possibly in your favour. Memory speed also changes the decode numbers. That is why the test measures llama.cpp on your machine in the same run, and does not use fixed numbers. It is still possible that your CPU makes one of the two thresholds harder or easier than it was on the reference's machine. The engine also runs only one model family, on the CPU only. It is a teaching engine, not a replacement for llama.cpp.

## Your task

1. Change `Model::forward` to take any number of tokens and run them as a batch, as described: all rows of a layer's weights against all tokens, with tiling, with the cache written before attention, with logits only for the last token (or none).
2. Add `matmul(out, weights, x, n_tok, rows, cols)` next to your `matvec`, with your threaded and AVX2 code. A single token should still be fast: decode uses the same function with `n_tok = 1`.
3. Make `generate` and `chat` feed the prompt as one batch.
4. Add `bench MODEL`:
   1. Load the model and run a short warm-up (4 tokens, then clear the cache) so that the file is in memory.
   2. Time one `forward` of 128 token ids (any ids) from an empty cache, and print `prefill_tok_s` as `128 / seconds`.
   3. Time 64 single-token `forward` calls that follow, each at the next position with its logits computed, and print `decode_tok_s` as `64 / seconds`.
   4. Time only the model, not the loading.
5. Look at decode too. Look for allocations inside the loops, threads waiting for each other, and the output layer. Every layer has several matrix products and each ends with all threads meeting, so an expensive meeting costs you per token.

## How it is tested

The test runs `llm.exe bench MODEL --threads T` with `T` the number of physical cores, at most 8. The first call is a warm-up and checks the format: two lines, `prefill_tok_s` and `decode_tok_s`, each followed by a positive number.

Then it measures 5 rounds. In each round it runs your `bench` and `llama-bench` (`-p 128 -n 0` for prefill and `-p 0 -n 64` for decode, same threads), and the order alternates between rounds, so that neither side always goes first on a cold or hot machine. For each of the two numbers it takes the ratio yours divided by llama.cpp's in each round, and the **median** of the 5 ratios must be at least **0.4** for decode and **0.2** for prefill. It also checks your prefill against your own decode, which does not depend on the machine: the median of prefill divided by decode must be at least **1.5**. Prefilling one token at a time gives about 1.1; the reference about 2.2. A failure shows all 5 rounds.

With `CRUX_SKIP_TIMING=1` in the environment, the test only checks the output format. That is for slow or busy machines and for continuous integration; use it while developing and run the real test on a quiet machine.

This test does not check that the batched model is correct. The stage 9, 10 and 11 tests do.

## Common mistakes

- **Batching in name only.** Looping `for token: matvec` inside a function called `matmul` reads all weights once per token and gives the same speed as before.
- **Computing the logits of every prompt token.** A quarter of the work for nothing.
- **Letting a token see the future** in the batch, or computing attention before the cache has the whole batch's keys and values.
- **Position bugs.** Token `j` of the batch is at position `pos + j`.
- **A tail of fewer than 4 tokens** (127 tokens, say) handled wrongly. Handle the leftover one by one.
- **Timing the load.** The first call touches 639 MB of file. Warm up first and time only the forward calls.
- **Too many threads.** More threads than physical cores usually makes it slower. The test uses at most 8.
- **Judging by a loaded machine.** A browser, a build or an antivirus scan changes both numbers. Measure on a quiet machine, and compare with the `stderr` rounds that the test prints.
- **Allocating memory in the inner loop.** A `std::vector` made for every row is slower than the arithmetic it feeds.

## How real engines do it

This course batches one prompt, and the guesses of stage 11. Servers that handle many users at once go further: Orca (OSDI 2022) schedules one model iteration at a time, so requests can join and leave a running batch. The trade-off is throughput against latency: a bigger batch gives more tokens per second overall, but each user waits for the whole batch step, so a single user sees a slower reply.

## Explain it back

Why is decode limited by memory and prefill by arithmetic, and what is the same 0.6 GB doing in each? Describe the two loop orders for a matrix product, and say what tiling adds. Why is attention in a batch run after writing the whole batch's keys and values to the cache, and what stops a token from seeing the future? Why does the test compare with llama.cpp on your machine in the same run instead of using fixed numbers, and what do the numbers depend on?

Why does batching the prompt raise the speed of prefill but not of decode? What would a server gain by mixing requests in one batch, and what would one user lose?
