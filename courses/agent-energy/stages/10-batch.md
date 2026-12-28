## What you are building

Until now the GPU served one request at a time. A busy service does not. It serves many requests at the same moment, called a **batch**, and the batch size B is how many are handled together. In this stage your program shows how that changes the energy of a task and, more interestingly, which of the three parts is left standing.

## The idea

### Why a batch is cheaper

Writing a token needs the model's whole set of numbers, its weights, to be pulled from memory. That pull is what takes the time and power of a decode step, and it costs about the same whether the step serves one request or sixty. Think of a bus: the fuel for the trip is nearly the same with 1 passenger or with 40, so the fuel per passenger falls fast. When many requests share a decode step, the energy per written token falls.

Reading the prompt is already done in big parallel steps, so a batch does not help prefill. And looking back is different for every request: each one has its own notes to go through. Sharing does not shorten that.

So with a batch, decode shrinks and the other two parts stay put.

### The batch table

A file lists measured decode rates. Each line is `B eC`: the batch size and the energy per written token at that size. The sample `data/batch.txt`:

```
1 5.03
2 2.63
4 1.34
8 0.68
16 0.36
32 0.20
64 0.121
128 0.123
```

At B = 1 a written token costs 5.03 J. At 64 it costs 0.121 J. The curve flattens: at 128 the card has reached a floor, and the number is no longer smaller. The table comes from the paper in stage 3, which measured two cards (A5000 and A6000). This stage uses the A6000 row, so a different card gives a different table. Every table has a line for B = 1.

To price a batch, scale the decode part by `eC(B) / eC(1)`, taken from the table. Nothing else changes.

### Shares

After the energy of a task is split into prefill, decode and context, work out each part's **share**: its percent of the total. They add to 100.

## Your task

Add the command

```
python main.py batch RATES TABLE B SPLIT_CALLS
```

`RATES` is the file from stage 8, `TABLE` the batch table, `B` a whole number, `SPLIT_CALLS` a file of `new hit C` lines. Compute the stage 8 energy, then multiply the decode part by the scaling factor. Print seven lines in this order:

```
prefill N
decode N
context N
total N
prefill_share N
decode_share N
context_share N
```

The first four are in joules for the task. The last three are percentages of the total. When the total is 0 (an empty file), print 0 for all seven.

If B is not in the table, print a message and exit with a nonzero code. Do not guess a value between lines.

Use the calls from stage 8 for the sample shape (the output of `cache`, saved to a file). The results are:

| B | prefill | decode | context | total |
|---|---|---|---|---|
| 1 | 342.0 | 6181.25 | 97.94125 | 6621.19125 |
| 8 | 342.0 | 835.636... | 97.94125 | 1275.577... |
| 64 | 342.0 | 148.694... | 97.94125 | 588.635... |

At B = 1 the shares are about 5.2, 93.4 and 1.5 percent. At B = 8 they are about 26.8, 65.5 and 7.7. At B = 64 they are about 58.1, 25.3 and 16.6. Decode dominates when requests are served alone and prefill takes over when many are served together.

Numbers are accepted within 1e-6 relative error (1e-9 absolute near zero). Print them in full. Write the decode scaling as a function that takes the table and B.

### What this does not tell you

The model is simple. It assumes that a batch of B requests does the same work as your task. Real servers mix many different requests, and their batch size changes from second to second. It also relies on the table from one card and one model.

## How it is tested

The test gives your command rates, tables, calls files and several batch sizes, and compares all seven lines with the correct values. It also checks that a B missing from the table gives a nonzero exit code. The tolerance is 1e-6 relative, or 1e-9 absolute near zero, so the zero case needs exact zeros.

## Common mistakes

- Scaling the whole total by the factor. Only decode is scaled.
- Dividing by `eC(B)` rather than `eC(1)`, or dividing the other way, so the decode grows.
- Computing shares as fractions rather than percents.
- Guessing a value for a batch size that is not in the table.
- Dividing by zero for an empty calls file.

## How real systems do it

Production servers batch requests continuously, so the batch size changes from one step to the next, while this stage uses one fixed number. The paper reports that the decode cost per token falls sharply as the batch grows, and that aggregate decode throughput levels off near 2,000 tokens per second. Batching helps decode only. Prefill and the KV-context term do not share, so at large batch sizes more of the energy goes to reading prompts and looking back. A bigger batch saves energy per token, but each request may wait longer for its turn.

## Explain it back

At B = 64 the context share is 16.6 percent, up from 1.5, although the context energy did not change. Explain how a part can grow its share without growing in joules.
