## What you are building

Now the model talks. You add the command

```
llm.exe generate MODEL N      (prompt text on stdin)
```

It tokenizes the prompt (special tokens such as `<|im_start|>` are parsed into their ids, as in stage 4), runs it through the model, and then keeps choosing the most likely next token, up to `N` tokens. It prints the **ids on one line**, separated by spaces. Generation ends early at a stop token, and the stop token itself is not printed.

For `The capital of France is` and `N = 12` the first five ids the reference prints are `12095 13 576 6722 315`. After that the two best choices are close in score, so the later ids can differ between machines. The test does not compare them.

To make this fast enough to use, you also build the real **key-value cache** into the model: the new token is run alone, and the earlier ones are never recomputed.

## The idea

### Greedy decoding

The model gives scores for the next token (stage 10). The simplest way to write text is to take the highest score, append that token to the text, and ask again. This is **greedy decoding**. It always gives the same answer for the same prompt, which makes it easy to test. (Stage 12 adds randomness.)

The loop:

1. Run the prompt through the model and get the logits of its **last** position.
2. `next = argmax(logits)`.
3. If `next` is a stop token, stop. Otherwise print it and count it.
4. Run `next` through the model as one new token, at the next position, and get its logits.
5. Go to step 2, until `N` tokens are produced.

### The cache: only the new token runs

In stage 9 you ran a whole list of ids for each question. If generation did that for every new token, the work would grow with every step: the 100th token would cost as much as the whole 99-token text before it.

But look at what attention reads from the past: the keys and values of earlier positions. A position's key and value depend only on the tokens up to and including it, because nothing looks forward. They never change once computed. So the model stores them, per layer, in the cache from stage 8, and a new token does this:

- run the new token alone through every layer, at position `pos` (the number of tokens already in the cache),
- in each layer, compute its `q`, `k`, `v`, rotate `q` and `k` for position `pos`, **append** `k` and `v` to that layer's cache, and call `attention` with `n_tokens = pos + 1`,
- add one to `pos`.

Two points need care. The rotary embedding of the new token uses its true position, **not** 0: the token after a 12-token prompt is at position 12. And the cache keeps its rows from call to call, so your `Model` is now a thing with state: a position counter and per-layer caches that live across calls.

With the cache the cost per token is the same each step (apart from the attention, which grows slowly with the length). The cost of the prompt is paid once.

### Stop tokens

Qwen3 has two special tokens that mean "the text is over":

- **151645**, `<|im_end|>`: the end of an assistant turn (chat).
- **151643**, `<|endoftext|>`: the end of a plain document.

When the model picks one of them, stop and do not print it. It does not count toward `N`.

### Why two correct engines can disagree

Your engine and llama.cpp both compute the same model, yet they can pick different tokens. At each step there is a gap between the best and second best choice. When that gap is wide, every correct engine agrees. When the two are almost tied (say the probabilities are 0.31 and 0.30), a tiny rounding difference in the logits flips the choice, and once the texts differ, everything after is different too.

Where do tiny differences come from? You round the inputs of each matrix product to 8 bits (stage 9). llama.cpp does that too, but its kernels group and add the numbers in a different order, and on processors with AVX-512 it uses different instructions. Floating-point addition is not associative, so different order gives slightly different sums. On top of that, llama.cpp by default keeps its key-value cache in 16-bit floats (f16), which rounds every stored key and value a little. Your cache is `float`. None of this is a bug on either side.

So the test does not ask for identical text. It asks you to agree wherever llama.cpp itself is sure, and it measures "sure" in log-probability: the gap between the logarithms of the two best probabilities. A gap of 0.6 means the best token is about `e^0.6 = 1.8` times as likely as the second. Below 0.6 the test treats the position as a near tie.

## Your task

1. Make `Model` keep its caches and position between calls. A method like `forward(tokens)` runs the tokens at positions `pos .. pos+n-1`, appends to the caches, and returns the logits of the last one.
2. Write `generate` as the loop above. Tokenize the prompt with your stage 4 tokenizer (special tokens parsed, no extra begin-of-text token). Feed the prompt, one token at a time for now (stage 14 makes this faster). Then loop.
3. Print the ids on one line. If the very first token the model chooses is a stop token, print an empty line.
4. `--threads T` is accepted anywhere on the command line, as before.

To read the output as text, turn the ids back into bytes with the decode function of your tokenizer.

## How it is tested

For 4 prompts picked at random from 8 (plain text, code, and chat turns like `<|im_start|>user\nName three primary colors.<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n`), the test runs `generate MODEL 32` and checks:

1. **Your cache agrees with no cache.** The output must have at most 32 ids and no stop token. Then the test runs your `logits` command over prompt plus your generated tokens, all at once. Each generated token must be the top token of that run, unless your own top two logits are within 0.3 of each other. If you rotate with the wrong position or read the wrong cache rows, this check fails first. Let `logits`, `generate` and `chat` share one `forward` function: if a batch of tokens and a single token are added up in a different order, the sums change by about one part in ten million, which can flip a very close call.
2. **llama.cpp, step by step.** The test starts `llama-server` (pinned release b13171) and asks it for its own greedy tokens for the same prompt, with the log-probabilities. It feeds llama.cpp's tokens through your `logits`. At every step where llama.cpp's top two log-probabilities are at least 0.6 apart, your top token must be the same as llama.cpp's. Across the 4 prompts at least 30 such steps must be compared.
3. **llama.cpp, whole text.** Your generated ids are compared with llama.cpp's from the start. A difference is forgiven only at the first step where llama.cpp's gap is below 0.6, and the comparison stops there. A difference anywhere else fails, and so does stopping at a different place when llama.cpp was sure.

Finally, there is a timing rule for the cache. The test gives a prompt of about 84 tokens and measures the whole run of `generate MODEL 1` and `generate MODEL 25`. The second run must take less than **6 times** as long as the first. With a cache, the extra 24 tokens cost 24 single-token steps, which is much less than the prompt. Without it, each token would run the whole text again and the ratio would be far above 6.

## Common mistakes

- **Position 0 for the new token.** The rotary embedding must use `pos`. The text then repeats or drifts, and check 1 fails.
- **Running the whole text again** for every new token. It works, and fails the timing rule.
- **Rotating twice.** Store `k` in the cache after the per-head norm and the rotation, and `v` as it is. If you rotate cached keys again at each step, they are corrupted.
- **Counting the stop token.** It is neither printed nor counted toward `N`.
- **Adding a begin-of-text token.** Qwen does not use one. Tokenize the prompt as it is.
- **Argmax over the wrong length.** The logits vector has 151 936 numbers.
- **Cache not reset.** If one process handles one prompt, this is fine. If you reuse the model for a second prompt, truncate the cache.
- **Blaming a near tie.** The test already forgives gaps under 0.6. If you fail at a larger gap, the difference is real. The usual cause is a small bug that stage 9 and 10 let through, such as a wrong rotary position for later tokens.

## How real engines do it

llama.cpp keeps the key-value cache in 16-bit floats by default, which halves its memory. The cost is a small rounding change in every stored key and value, which is why two engines can pick different tokens at near ties. Many servers also split the cache into fixed-size blocks that are allocated as the text grows. This is the idea behind paged attention, and it avoids reserving the longest possible length for every request.

## Explain it back

Why can the keys and values of earlier positions be stored and reused, and what would break if the model looked at later positions too? What position does the first generated token get? Give two reasons why a correct engine can pick a different token from llama.cpp, and say how the test avoids punishing it. Why does the timing test compare 1 token with 25 tokens and not time a single run?

Your cache is 32-bit floats and grows by about 230 KB per token. Which would you change first to serve more users on the same memory, and what would it cost in accuracy?
