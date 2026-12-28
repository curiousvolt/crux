## What you are building

Attention is the one place in a transformer where a token looks at other tokens. Everything else in the model works on one position at a time. In this stage you write one function in `llm.hpp`, inside `namespace llm`:

```cpp
void attention(float* out, const float* q, const float* k_cache, const float* v_cache,
               int n_tokens, int n_head, int n_kv_head, int head_dim);
```

It computes the attention output for **one** position, the newest one, which looks back over `n_tokens` positions (positions `0` to `n_tokens-1`, itself included). The test compiles its own small program that includes your `llm.hpp`, calls `attention` on random numbers, and compares with a plain Python version.

For Qwen3-0.6B the numbers are `n_head = 16`, `n_kv_head = 8`, `head_dim = 128`.

## The idea

### Queries, keys and values

Before attention, each position has been turned into three vectors by three matrix products (you will write those in the next stage):

- a **query**: what this position is looking for,
- a **key**: what this position offers to others,
- a **value**: what this position hands over if someone picks it.

The new position compares its query with the key of every position so far. The comparison is a dot product. A big dot product means "this one is relevant". Then it takes a weighted average of the values, with more weight on the relevant positions.

Here is the smallest useful example. One head, `head_dim = 2`, two positions:

```
q  = (1, 0)
k0 = (1, 0)   v0 = (10, 0)
k1 = (0, 1)   v1 = (0, 10)
```

1. Scores are dot products: `q.k0 = 1`, `q.k1 = 0`.
2. Scale each by `1/sqrt(head_dim) = 0.7071`: the scores become `0.7071` and `0`.
3. Softmax turns scores into weights that are positive and add up to 1: `e^0.7071 = 2.028` and `e^0 = 1`, so the weights are `2.028/3.028 = 0.670` and `1/3.028 = 0.330`.
4. Output is the weighted sum of the values: `0.670*(10,0) + 0.330*(0,10) = (6.70, 3.30)`.

The query pointed at key 0, so the output is mostly value 0.

### Why divide by sqrt(head_dim)

A dot product of two vectors with 128 random-ish numbers each has a spread about `sqrt(128)` times bigger than one with a single number. Big scores make softmax almost all-or-nothing: one weight near 1, the rest near 0. Dividing by `sqrt(head_dim)` keeps the scores at a sensible size. It is a fixed constant, not something the model learns. The original paper calls this scaled dot-product attention.

### Softmax, safely

You wrote `softmax` in stage 5. Reuse it. It subtracts the largest score before calling `exp`. The test has a case with scores around 100, where `exp(100)` overflows a `float` to infinity and you would get `nan`. The subtraction does not change the result, because the same factor cancels in the division.

### Many heads

One attention is called a **head**. The model runs many in parallel, each with its own query, key and value vectors of `head_dim` numbers. Different heads learn to look for different things. Qwen3-0.6B has 16 query heads, so the query vector for one position is `16 * 128 = 2048` floats: head 0 is the first 128, head 1 the next 128, and so on. The output has the same layout, and each head's output is written to its own 128 floats.

### Grouped-query attention

Keys and values are the expensive part to keep: you store them for every past position (next section). So Qwen3 uses fewer key and value heads than query heads: **8 key-value heads for 16 query heads**. Two neighbouring query heads share one key-value head:

| Query heads | Key-value head |
|---|---|
| 0, 1 | 0 |
| 2, 3 | 1 |
| ... | ... |
| 14, 15 | 7 |

The rule is `kv_head = h / (n_head / n_kv_head)` with integer division, so `h / 2` here. The test also uses 6 query heads sharing 1 key-value head, so do not hard-code the 2. Sharing key-value heads is called grouped-query attention (GQA). With one key-value head it is called multi-query attention; with as many as query heads it is ordinary multi-head attention.

### The key-value cache layout

The keys and values of past positions never change. When the model processes a new token, all it needs of the past are those stored keys and values, so we keep them. That store is the **key-value cache**. In this stage you only read it. In stage 9 you fill it.

For one layer, `k_cache` is a flat array of `n_tokens` rows. Each row holds the keys of one position for every key-value head: `kv_dim = n_kv_head * head_dim = 1024` floats. `v_cache` has the same layout. The key of position `t`, key-value head `g`, element `d` sits at:

```
k_cache[t * kv_dim + g * head_dim + d]
```

Appending a position adds one row at the end, which is why the rows are the outer index. The cache costs `2 * 1024 * 4 = 8 192` bytes per layer per position, so 28 layers cost about 229 KB per token as `float`. A thousand tokens is about 229 MB.

### No future

The newest position may look at itself and everything before it, and never at later positions. Here that is automatic: the cache holds only positions `0..n_tokens-1`, so there is nothing later to see. (Training and batched prefill need an explicit mask. You will meet that in stage 14.)

## Your task

Write `attention` as declared above. Requirements:

- For each query head, compute the score of every position as the dot product of the query with the key of the mapped key-value head, divided by `sqrt(head_dim)`. Then take the softmax over the positions, and the weighted sum of the value vectors.
- Query head `h` uses key-value head `h / (n_head / n_kv_head)`, with integer division. Do not hard-code the group size of 2, because the test uses other shapes.
- Every one of the `n_head * head_dim` output values must be written. The output buffer may hold old values.
- Scratch memory is allowed, and `n_tokens` is not small in general.
- Plain loops are enough. Speed matters in stage 14.

## How it is tested

The test builds a C++ program that includes your `llm.hpp`, sends it six cases on stdin, and compares what `llm::attention` writes with a Python version of the same maths (`float` inputs, double-precision sums). Each case is one call:

| Case | Shape (`n_tokens, n_head, n_kv_head, head_dim`) |
|---|---|
| one position, one head | 1, 1, 1, 4 |
| plain multi-head | 5, 2, 2, 8 |
| 4 query heads sharing 2 key-value heads | 7, 4, 2, 8 |
| Qwen3-0.6B's own shape | 12, 16, 8, 128 |
| 6 query heads sharing 1 key-value head | 30, 6, 1, 16 |
| large scores (queries 30 times bigger) | 9, 4, 4, 32 |

Every output value must be within an absolute error of `2e-4`. The output array starts filled with `12345.0`, so a function that adds into `out` instead of writing it fails. The cases come in a random order. A wrong answer is reported with the head and element, and which key-value head that head should use.

## Common mistakes

- **Forgetting the scale.** The scores are then too big and the output looks "too sure". The one-position case still passes (softmax of one number is 1), so that case alone cannot catch it.
- **Wrong key-value head.** `h % n_kv_head` is not `h / group`. For 4 query heads and 2 key-value heads, heads 0 and 1 share head 0, not heads 0 and 2.
- **Wrong cache index.** The row is `kv_dim` long, not `head_dim`. Index `t * kv_dim + g * head_dim + d`.
- **Overflow.** Using your own `exp` without subtracting the maximum. Use the stage 5 `softmax`.
- **Adding to `out`** without clearing it first.
- **Integer division of the scale.** `1 / std::sqrt(head_dim)` is fine; `1 / head_dim` as ints is `0`.

## How real engines do it

Real engines store the same cache and read it the same way, but they change how the attention is computed. FlashAttention computes the softmax in blocks and never writes the full row of scores to memory, using an online softmax that keeps a running maximum and sum. The trade-off is more arithmetic per block in exchange for far fewer memory reads, which matters most for long prompts. Grouped-query attention also reduces the cache itself, because it stores one key and one value per key-value head rather than per query head.

## Explain it back

In your own words: what do the query, key and value of a position each do, and why are scores divided by `sqrt(head_dim)`? Which key-value head does query head 11 use in Qwen3-0.6B, and what do you save by sharing key-value heads? Where in `k_cache` is element 5 of key-value head 3 of position 7?

Why does grouped-query attention save memory, and what does it cost in quality? Why is FlashAttention faster for long prompts even though it does more arithmetic?
