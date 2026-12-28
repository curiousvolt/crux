## What you are building

This is the stage where the model first runs. You add a `Model` to your engine that holds the weights of Qwen3-0.6B and runs token ids through its 28 identical layers, and a command that shows the result:

```
llm.exe hidden MODEL L      (token ids on stdin, separated by white space)
```

It runs all the tokens through the **first L layers** and prints the **hidden state of the last token**: 1024 numbers, one per line, in `%.6g` format. `L = 0` means no layers: the output is just the embedding row of the last token. `L = 28` is the full model, before the final output step (that is stage 10).

The hidden state is the model's working vector for one position. A token enters as its embedding row, and each layer adds to it.

## The idea

### The numbers in the file

Everything you need is in the GGUF file. The sizes are stored as keys (the architecture is `qwen3`):

| Key | Value | Meaning |
|---|---|---|
| `qwen3.block_count` | 28 | layers |
| `qwen3.embedding_length` | 1024 | hidden size, `dim` |
| `qwen3.feed_forward_length` | 3072 | width of the feed-forward part |
| `qwen3.attention.head_count` | 16 | query heads |
| `qwen3.attention.head_count_kv` | 8 | key-value heads |
| `qwen3.attention.key_length` | 128 | `head_dim` |
| `qwen3.attention.layer_norm_rms_epsilon` | 1e-6 | added inside RMSNorm |
| `qwen3.rope.freq_base` | 1000000 | `theta` for rotary positions |

Read them from the file, not from this table. The tensors of layer `N` are named `blk.N.something.weight`. GGUF lists dimensions as `[columns, rows]`, so a matrix with `dims = 1024 2048` has 2048 rows of 1024 numbers. Here is what `llm.exe info MODEL` shows for layer 0:

| Tensor | Type | GGUF dims | Meaning |
|---|---|---|---|
| `attn_norm.weight` | f32 | 1024 | scale for the RMSNorm before attention |
| `attn_q.weight` | q8_0 | 1024 2048 | query projection: 1024 in, 2048 out (16 heads of 128) |
| `attn_k.weight` | q8_0 | 1024 1024 | key projection: 1024 in, 1024 out (8 heads of 128) |
| `attn_v.weight` | q8_0 | 1024 1024 | value projection |
| `attn_q_norm.weight` | f32 | 128 | per-head RMSNorm scale for queries |
| `attn_k_norm.weight` | f32 | 128 | per-head RMSNorm scale for keys |
| `attn_output.weight` | q8_0 | 2048 1024 | output projection: 2048 in, 1024 out |
| `ffn_norm.weight` | f32 | 1024 | scale for the RMSNorm before the feed-forward |
| `ffn_gate.weight` | q8_0 | 1024 3072 | gate projection |
| `ffn_up.weight` | q8_0 | 1024 3072 | up projection |
| `ffn_down.weight` | q8_0 | 3072 1024 | down projection |

The embedding table `token_embd.weight` is q8_0 with dims `1024 151936`: one row of 1024 numbers for each of the 151 936 tokens. Note that the query is wider (2048) than the hidden size (1024). That is fine: the output projection brings it back to 1024.

A "projection" is a matrix-vector product: `out[r]` is the dot product of row `r` of the weight with the input. That is the `matvec` you wrote in stages 5 to 7.

### One layer, step by step

Call the hidden state of the token `x` (1024 numbers). One layer has two blocks, and each block adds its result to `x`.

The attention block first normalises `x` with `attn_norm` (RMSNorm), giving `h`. Then it computes `q = Wq h` (2048 numbers), `k = Wk h` and `v = Wv h` (1024 numbers each). Qwen3 does one extra thing here: it cuts `q` into 16 heads of 128 and `k` into 8 heads of 128, and runs RMSNorm on each head separately, with the 128-number weights `attn_q_norm` and `attn_k_norm`. The same weights are used for every head. `v` gets no norm. The rotary embedding is then applied to every head of `q` and of `k`, at this token's position (0 for the first token of the prompt, 1 for the next, and so on). It is not applied to `v`. The layer appends `k` and `v` to its cache, runs `attention` from stage 8 to get 2048 numbers, and adds `Wo` applied to that result to `x`. This adding is the **residual**: the layer adds its result to what was already there instead of replacing it.

The feed-forward block normalises `x` with `ffn_norm`, computes `gate = Wgate h` and `up = Wup h` (3072 numbers each), forms `m = silu(gate) * up` element by element, and adds `Wdown m` to `x`.

Run this 28 times, each time with that layer's own weights, and `x` is the hidden state after 28 layers.

Two details are easy to get wrong.

**Norm, then rotate.** Qwen3 normalises each query and key head first and applies the rotary embedding second. Older models (Llama) have no per-head norm at all.

**Rotary embedding with its pairing.** In stage 5 you wrote `rope`. For a head of 128 numbers, element `k` is paired with element `k + 64` (not with `k + 1`). Pair `k` is rotated by the angle `pos * theta^(-2k/128)` with `theta = 1 000 000`. Because the angle depends on the position, a query and a key get a different rotation if they are at different positions, and their dot product ends up depending on how far apart they are. At position 0 the angle is 0, so nothing changes.

### Keeping the cache per layer

Every layer has its own `k` and `v` for each past position, so there is one key cache and one value cache per layer, each growing by one row of 1024 floats per token (the layout from stage 8). The simplest way to run a prompt is token by token: for each token in order, put it through all `L` layers, appending to the caches as you go. When token number `p` reaches attention in layer `l`, the cache of that layer holds positions `0..p` (itself just appended), so you call `attention` with `n_tokens = p + 1`.

You only print the last token's hidden state, but you must run all the earlier tokens, because the last token looks at their keys and values.

### Why the error is 1 to 3 percent

The weights are stored as 8-bit integers with one scale per 32 numbers. The matvec you wrote in stage 7 also rounds its **input** vector to 8-bit blocks (one scale per 32 values), so that the dot products can use integer instructions. That rounding changes each input number by up to about 0.4 percent of the largest number in its block. It happens in every projection of every layer, and the errors pile up. After 28 layers the vector is about 1 to 3 percent away from the exact result. That is why the test cannot ask for equality.

The expected values were made like this. A short NumPy program (`oracle/exact.py` in the course folder) runs the same maths in float64 over the same 8-bit weights, with no rounding of inputs. That program was itself checked against Hugging Face Transformers running the original bf16 weights of Qwen3-0.6B, on five short prompts. The two differ in the last hidden state by about 2 percent (median 0.018 to 0.028 relative difference) because the 8-bit weights are slightly different from the original ones, and they agree on the top next token about 90 percent of the time (0.82 to 0.95 depending on the prompt). So the exact answer is itself a little off from "the real model", and an engine that rounds inputs is a little off from that. For a model this size, this is how things are.

## Your task

1. Write a `Model` class (a header such as `model.hpp`, included from `llm.hpp`). It reads the sizes from the GGUF keys, finds every tensor by name, and keeps the per-layer caches.
2. Add a method that runs a list of token ids through the first `L` layers (`L` from 0 to 28) and returns the hidden state of the last token. For each id: take its row of `token_embd.weight` (stage 2 code), then do the layer steps above `L` times.
3. Add the `hidden` command to `main.cpp`: read ids from stdin, run the model, print 1024 values, one per line, with `%.6g`.

Notes:

- Put the weights in memory once. Do not copy the 639 MB file in pieces for every token. A memory map (stage 1 names the calls for Windows and Linux) is the simplest way: the q8_0 rows are then used straight from the file.
- Reuse your `rmsnorm`, `rope`, `silu` and `matvec` from stage 5 to 7, and `attention` from stage 8. The `rmsnorm` for one head is the same function called on 128 numbers with the 128-number weights.
- Use the `eps` from the file in every RMSNorm.
- A prompt can be many tokens. Do not assume a small fixed maximum.

A way to check by hand, before running the test:

1. `L = 0` with one id must print the same 1024 numbers as `llm.exe row MODEL token_embd.weight ID`.
2. With a single token, attention sees one position, so the softmax weight is 1 and the attention output of head `h` is exactly the value vector of key-value head `h / 2`. Print it and compare.
3. The hidden state of the very first token grows large: for the id 785 (`The`) it has a number near 6500 after 14 layers. Later tokens stay near 30. This is normal (see stage 10).

## How it is tested

The test takes 3 recorded token sequences (the first one always, two more at random) and, for each, runs `llm.exe hidden MODEL L` for `L` in 0, 1, 2, 14 and 28. The ids go on stdin separated by spaces. It reads your 1024 lines, and compares them with the float64 result using the **relative error**: the size of (yours minus exact), divided by the size of exact, where size is the square root of the sum of squares.

| `L` | Allowed relative error |
|---|---|
| 0 (embedding row only) | 0.002 |
| 1, 2, 14, 28 | 0.06 |

The reference solution gets 0.01 to 0.03 for the layers. A bug usually gives 0.3 or more. Each run has a 120 second limit, which is generous: even slow plain loops should run in seconds for sequences this short. If a run fails, the message says which `L` and which sequence, the relative error, and the first values of yours and the exact one.

## Common mistakes

- **Rotary pairs.** Pairing element `k` with `k + 1` instead of `k + 64`. A single token at position 0 is not rotated at all, so this bug only shows once a sequence has a second token.
- **Position numbers.** The first token of the prompt is position 0. Using 1, or restarting from 0 for each layer's cache, gives errors that grow with the prompt length.
- **Missing per-head RMSNorm** on `q` and `k` (a Llama habit), or applying it after the rotation, or applying it to `v`.
- **Norm over the whole vector.** The per-head norm is over each group of 128, not over all 2048.
- **Replacing instead of adding.** `x = Wo att` instead of `x = x + Wo att`. The same for the feed-forward block.
- **Normed vector kept as `x`.** The RMSNorm output is only the input of the projections. The residual stream `x` continues unnormalised.
- **GQA head mapping.** Using key-value head `h % 8` instead of `h / 2`.
- **Swapped dims.** GGUF dims are `[columns, rows]`. `attn_q.weight` has 2048 rows. Treating it as 1024 rows gives garbage or a crash.
- **Output format.** One number per line, nothing else on stdout.

## How real engines do it

Real engines run the same operations, but they often fuse small ones, for example the SiLU and the multiply, so that the intermediate vectors are never written to memory. Fusing saves memory traffic, which is the limit for decoding, but makes the code harder to read and to test one step at a time. Most engines also keep the attention and feed-forward weights in the quantized form you use, so that the memory read per token stays small.

## Explain it back

Describe the steps of one Qwen3 layer in order, and say which of them add to the residual. What is different about the queries and keys in Qwen3 compared with a plain transformer, and what is rotated and what is not? Why does the exact answer differ from yours by 1 to 3 percent even when your code is correct? How was the expected answer made, and how close is it to the real bf16 model?

Why does the residual form matter for a 28-layer model? What would happen to the signal if each layer replaced `x` instead of adding to it?
