## What you are building

Real work is rarely one call. An AI agent solving a task makes many calls, one after another. In this stage your program prices a whole task: a list of calls, one line each. It adds up the prompt tokens, the completion tokens, the looking back and the energy.

There is a well-known trap here, and the stage is built around it.

## The idea

### A task is a list of calls

Each line of a calls file has two numbers, `P C`: the prompt length and the completion length of one call. The sample below has two calls:

```
100 10
10 100
```

The first call reads 100 tokens and writes 10. The second reads 10 and writes 100.

### The trap

Energy is `eP*P + eC*C + eKV*K`. The first two terms are plain sums: you may add up all the P values and all the C values, and multiply by the rates. The third term is different.

K belongs to one call. It counts how far each token written in that call looks back, and that depends on that call's own P and its own C. If you add all prompts and all completions first and then compute K from the sums, you pair one call's prompt with another call's completion. That number does not describe any call that happened.

Try it with the two calls above:

- Call by call: the first call has K = 100*10 + 10*10/2 = 1050. The second has K = 10*100 + 100*100/2 = 6000. The total is 7050.
- From the totals: P = 110 and C = 110 give K = 110*110 + 110*110/2 = 18150.

The second number is more than twice too large. Whenever the calls differ in size, the totals method gives a wrong K, and the error grows with the size of the task. The right way is the first: work out K for each call, then add.

### Why it matters

This is the mistake that, according to the paper from stage 3, ruins a fit: if you build the K column from task totals, the fitted eKV collapses toward zero and the look-back term seems not to matter. You will meet the fit in stage 5. Getting the sum right now saves you that confusion.

## Your task

Add the command

```
python main.py task COEFFS CALLS
```

`COEFFS` is the JSON file from stage 3. `CALLS` is a text file with one call per line, `P C`, whole numbers. It may end with a blank line. Print five lines, in this order:

```
calls N
prompt N
completion N
reads N
total N
```

- `calls`: how many calls.
- `prompt`: the sum of all P.
- `completion`: the sum of all C.
- `reads`: the sum of K, worked out call by call.
- `total`: the energy in joules, `eP*prompt + eC*completion + eKV*reads`.

An empty file gives all zeros.

With the two calls above and `data/coeffs.json`:

```
calls 2
prompt 110
completion 110
reads 7050.0
total 593.12985
```

A second example, an agent that makes six calls with a growing history (the same calls you will build in stage 7):

```
2000 150
2950 150
3900 150
4850 150
5800 150
6750 400
```

gives `calls 6`, `prompt 26250`, `completion 1150`, `reads 5761250.0` and `total 6699.19125`.

Numbers are accepted within one part in a million (1e-9 absolute near zero). Reuse your stage 2 and stage 3 functions: write a function that takes the rates and the list of calls and returns these five values.

## How it is tested

The test gives your command several calls files and compares all five lines with the correct values. The files include an empty file, a single call, a file with a blank last line, and tasks where the calls differ greatly in size, which is where the totals method gives a wrong `reads` and a wrong `total`. Tolerance is 1e-6 relative.

## Common mistakes

- Computing `reads` from the sums of P and C. This is the trap above.
- Printing the energy as the sum of per-call totals but `reads` from totals, so the two lines disagree.
- Crashing on an empty file or a blank last line.
- Printing `calls` as a decimal. Use the whole count.

## How real systems do it

[Anthropic's write-up on its multi-agent research system](https://www.anthropic.com/research/multi-agent-research-system) reports that agents use about 4 times the tokens of chat and multi-agent systems about 15 times. Token totals are useful, but this stage shows they cannot give the energy of a task by themselves. The paper in this course also reports that building the look-back term from task totals silently drives its fitted eKV toward zero, which is the same mistake.

## Explain it back

Task A is one call with a prompt of 1000 tokens and a completion of 1000 tokens. Task B is ten calls, each with a prompt of 1000 and a completion of 100. Both write 1000 tokens in total. Work out the reads of each. Which is larger, and which part of the formula explains the gap? A dashboard that sums a day's tokens before applying the formula would make the same mistake. Which number would it get wrong?
