## The situation

Your engine runs on a small laptop, next to a browser with many tabs. After the model has taken its 639 MB, 512 MB of memory are left for the chat. The chat must hold 4,096 tokens, because its users paste in long letters and then ask about them. When the memory runs out, the laptop moves programs to the disk, and everything on it becomes slow.

- 512 MB for 4,096 tokens is 131,072 bytes for each token. The model has 28 layers, so one layer may use **4,681 bytes** for each token.
- The answers must stay right. Stage 9 will accept a result that is 6 percent away from the exact one. Rounding the inputs to 8 bits already uses up to 3. The memory may use half of what is left: **1.5 percent**.

## The idea

**Attention** is the one place in the model where a token looks at other tokens. Before it, every position gets three vectors:

- a **query**: what this position is looking for,
- a **key**: what this position offers,
- a **value**: what it hands over when somebody picks it.

The newest position compares its query with the key of every position so far. A large dot product means "this one matters". The scores become weights that add up to 1, and the output is the weighted average of the values.

The model does this 16 times side by side, with 16 **heads** of 128 numbers. Keys and values have only 8 heads, and two query heads share one of them. That is called **grouped-query attention**.

The keys and values of old positions never change, so a program keeps them. This store is the **key-value cache**. It holds 8 heads of 128 numbers twice, so **2,048 numbers** for each token in each layer.

## The decision

How does the cache store a number? These designs all work:

- **16-bit floats.** Every number has its own exponent and stands alone. It is stage 2 backwards.
- **One format for keys, another for values.** Keys stay 16-bit floats. Values go into blocks of 32 numbers with 8 bits each, which share one scale like the weights in the model file.
- **Blocks of 8 bits, with the largest number apart.** Each block keeps its largest number as a 16-bit float, and where it stood. The other 31 share a scale. The least memory, and the most code.

Why not simply blocks of 8 bits for everything? The largest number of a block sets the steps for the other 31. In the first layer of this model, a few places in every key hold a number more than 100 times as large as its neighbours.

**Shortcuts that fail:** keeping the 32-bit floats, blocks of 8 bits for keys and values alike, one scale for a whole head, and blocks with 4 bits.

## The floor

The material is bytes. How few could any format need?

Take a query that fits one position and no other. Its weight is 1, and the output is the value of that position. So the values must come back out with an error of at most 1.5 percent. Say a value lies between -1 and 1. How many steps of twice 0.015 fit in there? How many bits do you need to name one of them? Multiply by the 1,024 values of a position. We cannot prove such a number for the keys, so the floor counts them as free.

Write the floor in the record. Then predict, for your format, the bytes for one position, and the error when a block holds one number that is a hundred times as large as the rest.

## The limits

| Cost | Limit | Who needs it |
|---|---|---|
| Memory for one position of one layer, 80 and 1,200 stored | 4,681 bytes | everybody on the laptop, which has 512 MB to give |
| Error of the attention output, ordinary keys | 1.5 percent | the reader, who trusts the answer |
| The same, with one large number in each key head | 1.5 percent | the same reader |

**Question the requirement.** Which users need 4,096 tokens? Work out the first limit again for 2,048, and say which designs it lets in and what those users would lose.

## Your task

Everything goes into `namespace llm`, in a header that `llm.hpp` includes.

**1. Attention over plain floats.** You can check the other version against it.

```cpp
void attention(float* out, const float* q, const float* k_cache, const float* v_cache,
               int n_tokens, int n_head, int n_kv_head, int head_dim);
```

`k_cache` and `v_cache` have one row for each position, with `n_kv_head * head_dim` numbers. `q` and `out` have `n_head * head_dim`. For each query head `h`:

1. Its key-value head is `g = h / (n_head / n_kv_head)`, in whole numbers.
2. The score of position `t` is the dot product of the query head with the 128 numbers from `k_cache[t * n_kv_head * head_dim + g * head_dim]` on, times `1 / sqrt(head_dim)`. Without this factor the scores grow with the length of the vectors, and one position gets all the weight.
3. Your `softmax` from stage 5 turns the scores of all positions into weights.
4. The output of the head is the sum of weight times value. Write it; do not add it to what is there.

A small example with one head of 2 numbers: `q = (1, 0)`, keys `(1, 0)` and `(0, 1)`, values `(10, 0)` and `(0, 10)`. The scores are 0.707 and 0, the weights 0.670 and 0.330, and the output is `(6.70, 3.30)`.

**2. The cache of one layer, in your format.**

```cpp
class KvCache {
public:
    // positions: how many will be stored. More may come.
    KvCache(int n_kv_head, int head_dim, int positions);
    void append(const float* k, const float* v);  // one row of each
    int size() const;                             // positions stored
};

void attention(float* out, const float* q, const KvCache& cache,
               int n_tokens, int n_head, int n_kv_head, int head_dim);
```

`head_dim` is a multiple of 32 here. Rows are only ever added at the end. From stage 9 on, your model uses this class.

## How it is tested

First, six calls of the float version, compared with a plain Python version: every number within 0.0002. The shapes go from one position and one head to the shape of the real model, and one case has 6 query heads on a single key-value head. In one case the scores are so large that `exp` overflows if you do not subtract the largest first.

Then the cache, in the shape of the real model, filled with random numbers. The test counts every byte that your program gets from `new` for it, so an empty reserve counts as well. The error is the size of the difference divided by the size of the exact output. In the last run, one number in each key head is about 100 where the others are about 1, always at the same place. We found such numbers when we printed the keys of the real model.

The test cannot see how long reading your format takes. The numbers here are random, and stage 9 shows how your format does with the real ones.

## Measure it, then break it

Run the tests and compare the four numbers with your prediction. Then build a second format and run again. The record needs the costs of two.

**Delete.** Each number spends bits on a sign, on a size and on detail. Which of these can several numbers share? Share it, and see what it costs you.

**Break it.** Give the keys blocks of 8 bits with one scale, and nothing stored apart. How large may the largest number be until the steps are too coarse for the others? Now use what you know about the real keys: which blocks does your own format still handle badly?

## How real systems decide

- **llama.cpp** lets you choose. `--cache-type-k` and `--cache-type-v` set the format of keys and values separately, from `f32` through `f16` and `q8_0` down to `q4_0`. The default is `f16` for both ([server README](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md)).
- **KIVI**, a research format with 2 bits, looked at the numbers first. It found a few fixed places in the keys with very large numbers, and no such pattern in the values. So it gives keys and values different scales: one for each place in the keys, one for each token in the values ([the KIVI paper](https://arxiv.org/html/2402.02750v2), sections 1 and 3.2).

## Common mistakes

- Using `h % n_kv_head` for the key-value head. Query heads 0 and 1 share head 0.
- Stepping through the rows by `head_dim` instead of `n_kv_head * head_dim`.
- Adding to `out` without clearing it. The test fills it with 12345 first.
- Dividing by a scale in 32 bits and then storing it in 16. Divide by the one that you stored.

## Explain it back

1. How many times the floor does each of your two formats cost, and what do the extra bits pay for?
2. One large number sits in a block of 32. What happens to the other 31, and why does the size of the block matter?
3. What do you save by giving 16 query heads only 8 key-value heads? Which of your formats would still meet the first limit with 16?
4. Somebody offers you a format with half the bytes and an error of 3 percent. Which question do you ask before you say no?
