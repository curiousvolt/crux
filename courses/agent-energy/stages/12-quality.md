## What you are building

Your ranking in stage 11 shows which design uses the least energy. A design that does nothing uses almost none. What matters is energy for work that comes out right. So we need a second number: how often does each design get the answer right?

This stage turns marked results into a success rate, a range that says how sure we can be of it, and the energy spent for each correct answer.

**All success rates in this stage and the next are invented examples.** They are not measurements of any real system. The energy numbers are the ones from stage 11, rounded.

## The idea

### Quality is measured, not calculated

You can count the tokens of a design before running it, and that gave energy. But no count of tokens tells you whether the answer is right. A long conversation may be wrong, and a short one may be right. So quality has to be measured. Prepare a set of **test tasks** with known good answers. Run the design on each, and mark each answer right or wrong. The result is `passed` out of `total`.

### A rate from few tasks is uncertain

Say a design passes 16 of 20. The rate is 16/20 = 0.8. But if you ran it on another 20 tasks, you might see 14 or 18. Twenty tasks is a small sample, and chance moves the result. So 0.8 is the best single guess, not a certain truth.

A **range** says which true success rates are believable for the result you saw. We use the 95 percent **Wilson range**. Roughly, if you repeated the whole exercise many times, a range built this way would hold the true rate about 95 times in 100. It is not a promise about one case. The more tasks, the narrower the range.

With `z = 1.96`, `n = total` and `p = passed / total`:

```
centre = (p + z*z/(2n)) / (1 + z*z/n)
half   = z * sqrt(p*(1-p)/n + z*z/(4*n*n)) / (1 + z*z/n)
low    = max(0, centre - half)
high   = min(1, centre + half)
```

This is our stated rule for the range. Every term matters, so check each one against the formulas above.

Worked example, 16 of 20: p = 0.8, n = 20, z*z = 3.8416. Work the steps in order. The check is a centre of 0.75166, a half-width of 0.16768, and a range from 0.584 to 0.919.

1. What is `z*z/n`, and so what is the shared divisor?
2. What is the centre? Start from `z*z/(2n)` on the top.
3. What is inside the square root? Work out the two parts, add them, then take the root.
4. What is `half`?
5. What are `low` and `high`? Clamp them so they stay between 0 and 1.

So 16 of 20 is believable for true rates from about 0.58 to 0.92. That is wide. The range keeps inside 0 to 1, which is what `max` and `min` do. For 0 of 20 the range is 0 to 0.16, not exactly 0.

### Energy per correct answer

The energy per output token is a poor way to call a design efficient: a design that writes many tokens cheaply looks good even if its answers are wrong. A fairer number is the **energy per correct answer**. If a task costs `joules` and a design is right with probability `rate`, then you need on average `1/rate` runs per correct answer, so the cost is `joules / rate`.

This number assumes two things. You must retry until the answer is right, and you must be able to tell when an answer is right. If you cannot check answers, you cannot retry sensibly, and the number is a guide only.

## Your task

Add the command

```
python main.py quality RESULTS
```

`RESULTS` has lines `name passed total joules`: a name without spaces, two whole numbers (`total` is at least 1) and the mean energy per task in joules, above 0. Print, in input order, one line per design:

```
name rate low high joules_per_correct
```

`rate` is `passed/total`, from 0 to 1. `low` and `high` are the Wilson range. `joules_per_correct` is `joules / rate`, or the word `none` when `passed` is 0.

The sample file `data/results.txt`, with invented rates, is:

```
solo 10 20 6621
three-parallel 16 20 22171
manager-of-three 15 20 25501
debate-of-three 18 20 25731
```

and the output is:

```
solo 0.5 0.2992949144298199 0.7007050855701801 13242.0
three-parallel 0.8 0.5839782779742401 0.9193436467288 27713.75
manager-of-three 0.75 0.5312949900419365 0.888139947210597 34001.333333333336
debate-of-three 0.9 0.6989617935882066 0.9721341060158468 28590.0
```

Look at the last column. Per energy, the debate looks best in stage 11 (about 0.20 joules per token (joules divided by all tokens, from stage 11) against 0.24 for solo), but per correct answer the single agent is cheapest in this invented data. Numbers are accepted within 1e-6 relative error, or 1e-9 absolute near zero. Write the range as a function, as stage 13 needs it too.

## How it is tested

The test gives your command several results files and compares every number with the correct one, within the tolerance above. The word `none` must appear exactly when no task passed. Inputs where nothing passes, or everything does, are valid, and `low` and `high` must stay between 0 and 1 there.

## Common mistakes

- Using `p` in place of the centre. The centre is shifted towards one half.
- Forgetting the `z*z/(4*n*n)` term inside the root.
- Dividing by zero for `joules_per_correct` instead of printing `none`.
- Using the energy per token as the efficiency number.
- Reading 0.8 as certain. With 20 tasks the range spans 0.58 to 0.92.
- Printing the lines in sorted order. Keep input order.

## How real systems do it

The Anthropic write-up says its team began with about 20 queries drawn from real usage, and that a few test cases were enough to see large effects. Small test sets are cheap to run, but every rate from them is uncertain, which is why this stage reports a range. Real evaluations also depend on how correctness is judged, and this stage does not model that judging step.

## Explain it back

A design passes 8 of 10 and another passes 80 of 100. They have the same rate. Which result do you trust more, and what does the range show about that? The Anthropic write-up started with about 20 queries. What does that tell you about how much to trust a rate from a small test set?
