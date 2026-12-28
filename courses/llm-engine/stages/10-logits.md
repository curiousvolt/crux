## What you are building

Stage 9 gave you the hidden state after 28 layers. This stage finishes the forward pass: it turns each hidden state into a score for every token in the vocabulary, and prints the best ones. You add the command:

```
llm.exe logits MODEL K      (token ids on stdin)
```

For every input position it prints one line with the **K highest-scoring tokens**: `id logit id logit ...`, highest first, with the logit written as `%.4f`. Line `t` says what the model expects as the token **after** position `t`.

This is the point where you can see the model "think": give it `The capital of France is` and the top token on the last line is ` Paris`.

## The idea

### From hidden state to scores

After the 28 layers, the last steps are:

1. **Final RMSNorm.** `h = rmsnorm(x, output_norm.weight)`, with the same `eps` as everywhere. The weight is a 1024-number f32 tensor named `output_norm.weight`.
2. **Output matrix.** `logits = W h`, with one row for each token in the vocabulary: 151 936 numbers. A **logit** is a raw score: bigger means "more likely next token". Row `i` of `W` is the model's description of token `i`, and the score is how well `h` matches it.

Where is `W`? Look at the tensor list of the file: there is no `output.weight`. Qwen3-0.6B uses **tied embeddings**: the output matrix is the same `token_embd.weight` that you used in stage 9 to turn ids into vectors. It has 151 936 rows of 1024, which is exactly what is needed. So reading a token and predicting a token share one table. (The Hugging Face config says `tie_word_embeddings: true`. Some larger models have a separate output tensor, so if `output.weight` exists, use it, and if not, use the embedding table.)

This one product is large: 151 936 rows of 1024 weights is about 155 million weights, a quarter of the whole model. Remember that for stage 14.

### From logits to probabilities

The probability of token `i` is `softmax(logits)[i]`, and softmax only depends on **differences** between logits: adding the same number to all logits changes nothing. That is why the test compares gaps from the top token and never the raw values. A gap of `g` between two tokens means one is `e^g` times as likely as the other.

Output recorded on the course laptop for the prompt `The capital of France is` (ids `785 6722 315 9625 374`), first two pairs of each line. Values can differ in the second decimal place on another machine:

```
1479 7.0472 15846 6.7654
315 17.9979 3283 16.6245
279 16.7406 6747 14.2612
374 18.8535 11 16.3875
12095 17.4512 279 14.2879
```

Reading it: after ` capital`, the best next token is 315 (` of`). After ` of`, 279 (` the`). After ` France`, 374 (` is`). After ` is`, 12095 (` Paris`) with logit 17.45; the next best, 279 (` the`), is 3.16 lower, so the model finds ` Paris` about `e^3.16 = 24` times as likely.

You need a **top-K**, not a full sort of 151 936 numbers for every position. `std::partial_sort` or a small heap does it. Sort by logit, highest first. For equal logits, smaller id first, so that your output is the same every run.

### Why the first position is different

Look at the first line above. After the single token `The`, the best logit is only 7.05, while every other line has its best around 17 to 19. The first position behaves differently in every large language model.

The model uses the first token as a place to park attention. Many positions have nothing useful to look at in some head, but softmax forces the weights to add up to 1, so the weight has to go somewhere. Models learn to send it to the first token. Researchers call this the **attention sink** (Xiao et al., 2023), and it comes with **massive activations** (Sun et al., 2024): a few numbers in the first token's hidden state are huge. You saw it in stage 9: for `The` as the first token, the hidden state after 14 layers has a number near 6500, while a normal token's largest number is around 30.

Now think about the 8-bit rounding. Each block of 32 numbers shares one scale, set by its largest number. If the block holds a number around 6500, one step of the 8-bit grid is `6500 / 127`, about 51. Other numbers in that block that are smaller than about 25 are rounded to zero. So at the first position, a part of the vector is rounded very coarsely, and the logits come out further from the exact ones than at any other position. At later positions the numbers are similar in size and the rounding is gentle. The first position is also the least useful prediction: after one token the model has almost no context.

This is not a bug in your engine, and llama.cpp has the same effect against exact arithmetic. So the test does **not** check the logit gaps at the first position.

### The tolerance: 1.0 plus 5 percent

Your inputs are rounded to 8 bits in every projection of every layer, so your logits differ a little from the exact ones. A single gap between two logits typically moves by about 0.1, and by up to 0.7 on the test sequences. The test allows an error of **1.0 plus 5 percent of the exact gap**. The flat 1.0 covers the typical case with room to spare. The 5 percent is there because larger gaps contain larger logits, and rounding errors grow with the size of the numbers they act on. A real bug (a missing norm, a wrong rotation) moves logits by several units and goes beyond that quickly.

## Your task

1. Add the final norm and the output projection to your `Model`: after the layers, `h = rmsnorm(x, output_norm)` and `logits = W h` for each position you need.
2. Make the model able to return logits for **every** input position, not just the last one. Run each token through all layers as in stage 9, and compute a logits vector after each.
3. Add the `logits MODEL K` command. For each position print the K best tokens, `id logit` pairs separated by single spaces, one line per position, `%.4f`. Ties by the smaller id first.

Keep the memory use sane: 151 936 floats per position is 600 KB, so for a prompt of 20 tokens you do not need to keep them all at once. Take the top K of each and move on.

A check by hand: for `The capital of France is`, the last line must start with `12095`, and its logit should be near 17.5.

## How it is tested

The test runs `llm.exe logits MODEL 20` on every recorded sequence (each with ids on stdin) and compares with the exact float64 result. It checks:

- there is exactly one line per input id, and each line has `id logit` pairs with at least 5 pairs;
- **top token:** at every position, including the first, if the exact top two logits differ by more than 1.0, your first token must be the exact top token;
- **gaps from the second position on:** for each of the exact top 5 tokens, the logit minus your top token's logit must be within `1.0 + 5%` of the exact value of the same difference. A token that is within 3.0 of the exact top but missing from your top 20 is also a failure.

A failure message shows the position, the text before it, and the exact and your lines.

## Common mistakes

- **No final norm.** Without `output_norm`, the logits are huge and the top token is wrong at once.
- **Wrong table orientation.** The embedding has 151 936 rows of 1024. Each logit is the dot product of one row with `h`. Using columns gives a crash or nonsense.
- **Only the last position.** The command prints a line for every input position.
- **Ascending order.** The best token comes first.
- **Format.** `%.4f`, a single space between numbers, `id` first and `logit` second, no trailing text.
- **Sorting everything.** A full `std::sort` of 151 936 pairs for each position works but is slow for long prompts. Use `partial_sort`.
- **A bug that stage 9 let through.** Stage 9 allows 6 percent of error, which can hide a small mistake in one layer. Here the top token is checked. If stage 9 passes but the top tokens are wrong, check the final norm first, then the rotary positions of later tokens.

## How real engines do it

Most models tie the input and output tables, as Qwen3-0.6B does. That saves about 155 million weights, which is a large part of a small model, and it means a token's output score is the dot product of the same vector that was used to read it. Larger models often keep two separate tables. That costs more memory but lets the input and output sides learn different things.

## Explain it back

What are the two steps between the 28th layer and the logits, and where does the output matrix come from? Why does the test compare gaps between logits and not the logits themselves? Explain why the first position is excluded from the gap check, and why the tolerance is 1.0 plus 5 percent and not, say, 0.01.

Why does tying the two tables save memory, and what might a larger model gain from keeping them separate?
