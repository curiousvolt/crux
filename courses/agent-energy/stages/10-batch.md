## The situation

Visitors of a help page ask your model questions. One card answers them. In a **quiet** hour one question comes each second, in a **busy** hour ten.

- **Time.** The page shows an answer when it is complete. A visitor who has waited 10 seconds leaves. The owner accepts that for 5 visitors in 100, so **95 of 100 answers must be there within 10 seconds**.
- **Energy.** The company has promised its customers 30 answers for each watt-hour of writing. That is **120 joules for an answer**, at any hour.

Every answer has 100 tokens.

## The idea

To write one token, the card reads all the model's weights from its memory. For 64 requests at once that costs not much more than for one. So requests are served together, in a **batch**, and the cost of each step is shared.

Reading a prompt and looking back are not shared, because each request has its own text. A batch changes only the decode part.

The file `data/batch.txt` holds joules for each written token, by batch size. The numbers are from the paper of stage 3, for an A6000 card:

| Batch size | 1 | 2 | 4 | 8 | 16 | 32 | 64 | 128 |
|---|---|---|---|---|---|---|---|---|
| J for a token | 5.03 | 2.63 | 1.34 | 0.68 | 0.36 | 0.20 | 0.121 | 0.123 |

In this stage a batch runs until all its answers are complete. Whoever comes in the meantime waits for the next one. The card does not know who will come, or when.

## The decision

The card is free, and a few requests are waiting. Start now, or wait for more? These rules all work:

- **A clock.** The first request in line starts it. When the time is over, the batch starts with everybody who is there.
- **Enough, or a clock.** Start as soon as a certain number is waiting. The clock is only for the hours when that takes too long.
- **Watch the traffic.** Look at how fast the last requests came, and wait for the number that this pace promises. More to keep track of, and a wrong guess when the pace changes.

An empty place in a batch costs energy. A wait to fill it costs the visitors time.

**Shortcuts that fail:** starting at once with whoever is there; waiting for a full batch of 32; and waiting for a smaller number without a clock.

## The floor

- **Energy.** Take the best row of the table. What does an answer of 100 tokens cost there? No batch can do better.
- **Time.** Take a visitor who is served at once and alone. One step costs `B * eC(B)` joules, and we give the card 240 watts for it. How long does each step take, and how long do 100 of them take?

Which batch size reaches each floor? Can one design reach both?

Then predict your design for the quiet hour. How many requests come while your card waits? What does an answer cost at that size, and how long does the first visitor in line wait in all?

## The limits

| Cost | Limit | Who needs it |
|---|---|---|
| Writing energy, quiet and busy hour | 120 J an answer | the company, which promised 30 answers for a watt-hour |
| Time until 95 in 100 answers are complete | 10 seconds | the visitors, who leave |

**Question the requirement.** The 10 seconds count until the whole answer is there. What if the page showed every word as it is written? Which part of a visitor's wait would still matter, and what would you do with your rule?

## Your task

**1.** `python main.py batch RATES TABLE B SPLIT_CALLS` prices calls that run in batches of size B. Work out the energy as in stage 8, then multiply the decode part by `eC(B) / eC(1)` from the table. Print seven lines, `name value`: `prefill`, `decode`, `context`, `total`, then `prefill_share`, `decode_share`, `context_share`. The shares are percentages of the total. When the total is 0, print 0 for all seven.

If B is not in the table, stop with a message and a nonzero exit code. Do not guess a value between two lines.

With the output of `cache` for `data/shape.json`:

| B | prefill | decode | context | total |
|---|---|---|---|---|
| 1 | 342.0 | 6181.25 | 97.94125 | 6621.19125 |
| 8 | 342.0 | 835.636... | 97.94125 | 1275.577... |
| 64 | 342.0 | 148.694... | 97.94125 | 588.635... |

**2.** `python main.py serve SERVICE TABLE ARRIVALS` is your design. `SERVICE` is `{"watts": 240, "answer_tokens": 100}`, as in `data/service.json`. `ARRIVALS` has one number on each line: the second at which a request arrives, earliest first. Print a line for each batch, with the second at which it starts and the number of requests in it:

```
start count
```

- Requests are served in the order in which they came. A batch starts when its last request is there, or later.
- A batch runs at the next size in the table. Five requests run as 8, and the empty places cost as much as the full ones. The largest size in the table is the most a batch can hold.
- A batch of size B takes `answer_tokens * B * eC(B) / watts` seconds. The next one cannot start earlier.
- Everybody gets an answer, also the last request.
- At every moment your rule knows only the requests that have arrived. The end of the file is not news either: the card does not know that nobody else will come.

For requests at 0, 0.5 and 0.6 seconds, a card that starts at once would print:

```
0.0 1
2.0958333333333337 2
```

## How it is tested

The test compares `batch` with the right answers, for several tables and sizes. Then it sends 2,000 requests at one a second and 5,000 at ten a second to `serve`, always the same ones, with random gaps. It checks the rules above, and it cuts the file off at five places. The batches before the cut must stay the same.

The 240 watts and the equal length of all answers are our own assumptions. Real answers differ in length, and then a batch waits for its longest one. The test does not see that.

## Measure it, then break it

Run the tests and compare the four numbers with your prediction. Then build another rule, not only another number of seconds. The record needs the costs of two designs.

**Delete.** If your rule has two parts, take one out and run again. Which of the four numbers needed it?

**Break it.** Make the visitors wait longer, one second at a time, until a limit stops you. Then write an `ARRIVALS` file with 30 requests a second for one minute, and run `serve` on it. When does the last batch start? Work out from the table how many requests a second this card can serve at all.

## How real systems decide

- **NVIDIA Triton** has a batcher with a setting for the longest delay. A batch starts when it is as large as allowed, or when a request has waited that long. Without the setting it does not wait at all. The guide says to make the delay longer until your limit on time is reached ([Triton: batcher](https://docs.nvidia.com/deeplearning/triton-inference-server/user-guide/docs/batcher.html)).
- **Orca** removed much of this decision for language models. It chooses again after every step, so an answer that is complete leaves the batch and a new request takes a place at once ([Orca, OSDI 2022](https://www.usenix.org/conference/osdi22/presentation/yu)). This is called **continuous batching** ([Hugging Face: continuous batching](https://huggingface.co/blog/continuous_batching)). In a quiet hour the places are still empty.

## Common mistakes

- Scaling the whole total in `batch`. Only decode is shared.
- Dividing the wrong way round, so that decode grows with the batch.
- Printing shares as fractions, or dividing by zero for an empty file.
- Pricing 5 requests as 5 places. The card runs 8.
- Letting a new batch start while the card is still busy.

## Explain it back

1. In the busy hour even a card that never waits fills its batches. Where do those requests come from?
2. Give the four numbers of both your designs. For which kind of page would the one you rejected be right?
3. A rule that waits for a fixed number can be fine in one hour and fail in the other. In which hour does your number fail, and what does the clock do about it?
4. At batch size 64 the looking back takes 16.6 percent of the energy of the sample task, up from 1.5. Its joules did not change. Explain that.
