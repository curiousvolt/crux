## What you are building

Greedy decoding always writes the same text. For chat and stories you want variety, which means choosing the next token **at random**, with the likely tokens chosen more often. In this stage you write the sampler, and a command that lets the test look inside it:

```
llm.exe sample
```

On stdin: a first line `TEMP TOP_K TOP_P MIN_P U`, then any number of logits (one per token id, starting at id 0, separated by white space). On stdout: the candidates that survive the filters, one line `id p` each (`p` as `%.6f`), most likely first, and then a line `pick ID`.

You also give `generate` the options `--temp`, `--top-k`, `--top-p`, `--min-p` and `--seed`.

## The idea

### From logits to probabilities

Softmax turns logits into probabilities: `p[i] = e^(logit[i]) / sum of e^(logit[j])`. With a **temperature** `T` you divide the logits first: `e^(logit[i]/T)`. Low temperature (below 1) makes the best token even more likely, and `T` near 0 is the same as greedy. High temperature flattens the distribution and makes unlikely tokens more common.

Sampling then means: draw a random number `U` between 0 and 1, and walk down the tokens from most to least likely, adding up probabilities. The first token where the running total passes `U` is the pick. A token with probability 0.7 owns 70 percent of the interval, so it is picked 70 percent of the time.

### Filters: cutting off the tail

A model gives some probability to thousands of nonsense tokens. Each is tiny, but together they are not, and a random draw will sometimes land there and ruin the sentence. So we cut the tail first. There are three common filters, and llama.cpp applies them in a fixed order:

1. **Top-k:** keep only the `k` most likely tokens. `k = 0` means off.
2. **Top-p** (also called nucleus sampling, Holtzman et al.): keep the smallest group of most likely tokens whose probabilities add up to at least `p`. If the model is sure, that group is small; if it is unsure, it is large. `p = 1` means off.
3. **Min-p** (from a 2024 paper): keep the tokens whose probability is at least `min_p` times the probability of the best token. If the best has 0.6 and `min_p = 0.1`, the limit is 0.06. `min_p = 0` means off.

Then the temperature is applied, to what is left.

The order matters, and so does which probabilities each step uses. The rule here, which is llama.cpp's default order (`top_k`, `top_p`, `min_p`, `temperature`):

- Top-p and min-p look at probabilities at **temperature 1**, computed by softmax over the tokens that are **still in the list** at that point (so after top-k, the remaining probabilities are renormalised to add to 1).
- Only at the end are the kept tokens' probabilities computed again with temperature `TEMP`, again over the survivors only. A `TEMP` of 0 means greedy in `generate`; in `sample`, print the probabilities at temperature 1 then (the test does not use it).

The sort is by logit, highest first. If two tokens have the same logit, the smaller id goes first. This makes the output of your sampler the same every time.

### A worked example

Logits for ids 0 to 3: `1 0 3 2`. Sorted: id 2 (3), id 3 (2), id 0 (1), id 1 (0).

Probabilities at temperature 1: `e^0 = 1`, `e^-1 = 0.368`, `e^-2 = 0.135`, `e^-3 = 0.050`. Sum 1.553, so 0.644, 0.237, 0.087, 0.032.

- **top-p = 0.8.** Running total: 0.644, then 0.881, which is at least 0.8. Keep id 2 and id 3. (A tiny top-p such as 0.0001 still keeps one token: you stop at the first token even when it is more than enough.)
- **min-p = 0.2.** Limit = 0.2 * 0.644 = 0.129. Ids 2 (0.644) and 3 (0.237) pass; id 0 (0.087) does not.
- **temperature 0.5** on the two survivors: `e^0 = 1`, `e^(-1/0.5) = 0.135`, sum 1.135, so id 2 gets 0.881 and id 3 gets 0.119.

With `U = 0.9`: the running total is 0.881 after id 2, which is not above 0.9, and 1.000 after id 3. The pick is **id 3**. The reference prints for `0.5 0 0.8 0.0 0.9` and logits `1 0 3 2`:

```
2 0.880797
3 0.119203
pick 3
```

Notice that the temperature changed the numbers but not which tokens survived: the filters ran on temperature 1.

### Seeds

For `generate`, the program draws a fresh `U` at every step. If the random numbers come from a generator that you start from `--seed`, then the same seed gives the same sequence of numbers, and so the same text. That is what makes a sampled run repeatable. C++ has `std::mt19937_64` and `std::uniform_real_distribution<double>(0, 1)`, which is enough. llama.cpp draws its random numbers in its own way, so your text will not match llama.cpp's for the same seed. The test does not ask for that.

`--temp 0` (and the default, when no option is given) means greedy: no randomness, the top logit wins. Qwen's own suggestion for non-thinking replies is `--temp 0.7 --top-p 0.8 --top-k 20`. Greedy is fine for tests, but it can loop in long texts.

## Your task

1. Write `filter_candidates(logits, n, params)` that returns the kept tokens with their final probabilities, most likely first. Write `pick(candidates, u)`.
2. Write the `sample` command: read `TEMP TOP_K TOP_P MIN_P U` and the logits, print each kept candidate as `id p` with `%.6f`, then `pick ID`.
3. Give `generate` the options `--temp T` (default 0), `--top-k K` (default 0, off), `--top-p P` (default 1), `--min-p P` (default 0) and `--seed S` (any default). Replace the argmax of stage 11 with the sampler when `--temp` is above 0. Stop tokens, `N` and your guesses work as before: the sampler chooses at each row of a pass, in order, and stops at the first wrong guess. So it draws one number for each token, and the same seed gives the same text with and without guesses.

Details to decide carefully:

- Use `double` for sums. The test compares at `1e-4`.
- A running total can end just below 1 because of rounding. If `U` is never passed, pick the last candidate.
- The `sample` command takes any number of logits, from 6 to a full 151 936. Do not assume the size.

## How it is tested

**The `sample` command.** Ten cases, each with random logits (6, 20 or 200 of them, sometimes with a deliberate tie) and a random `U`: temperature alone, top-k 5, top-p 0.9, min-p 0.1, the combination `0.7 40 0.95 0.05`, top-k 3 then top-p 0.5 at temperature 1.5, temperature 2, a tiny top-p of `0.0001`, and two small fixed cases that check the top-p cut at the token that reaches p. The test computes the expected list in Python and requires the same ids in the same order, each probability within `1e-4`, and the same `pick`.

**The `generate` options.** The test runs `generate MODEL 12 --temp 0.8 --top-k 40 --top-p 0.95 --min-p 0.05 --seed 7` twice on one prompt. The two outputs must be identical and not empty. Then `--temp 0` must give the same ids as no sampling options at all. Last, the test runs `--temp 1.5` with 24 tokens and seeds 1 to 4. The four texts must not all be the same. A build that ignores `--temp` (always greedy) or `--seed` (the same random numbers every time) gives one text and fails.

## Common mistakes

- **Wrong order.** Applying temperature first, or min-p before top-p. Follow the order top-k, top-p, min-p, temperature.
- **Not renormalising** after top-k. Top-p adds probabilities up to `p`, so they must be probabilities among the tokens left in the list.
- **Top-p off by one.** Keep the token that makes the total reach `p`, not the one before it.
- **Forgetting the tie rule.** Equal logits: smaller id first. A plain `std::sort` on logits alone does not promise that.
- **Min-p against the wrong "best".** It is the probability of the best token in the list at that point, at temperature 1.
- **Temperature divides the logits**, it does not divide the probabilities.
- **Pick rule.** The first token where the total **passes** `U` (`U < total`), walking from the most likely.
- **A new random generator for every token.** Create it once, from the seed.
- **Greedy not preserved.** `--temp 0` must go through the argmax path, not through the sampler with a division by zero.

## How real engines do it

Many chat tools use top-k or top-p, often with a temperature, and llama.cpp exposes the whole chain as options. Min-p is newer: it keeps the tokens whose probability is at least a fixed fraction of the best token's. Greedy decoding is repeatable. Sampling gives variety, and the seed is what makes a sampled run repeatable.

## Explain it back

Why filter the tail of the distribution at all? Explain top-p and min-p in a sentence each, and say why they run before the temperature in llama.cpp's order. Work out by hand which tokens survive top-p 0.9 on probabilities 0.5, 0.3, 0.15, 0.05. How does a seed make a random generation repeatable?

What is the trade-off between a repeatable answer and a varied one? Why does a fixed seed make a sampled run repeatable, and what would a changing seed do to a test?
