## The situation

A small fund has 1,000 trading ideas. Every night it tests all of them again on 4,000 days of prices. For each idea a model learns from past days and predicts the days that follow, then learns again and predicts the next ones, up to the end of the history. This is a **walk-forward** test.

Two numbers set the limits:

- The rented machine trains on 40 million rows a night. That is **40,000 rows** for each idea.
- Trading costs take a third of what a perfect model could predict. A model that loses more than two thirds of it, **66 percent**, leaves nothing.

## The idea

One round of learning and predicting is a **fold**: a training window, then a test window.

The training window must stop early. A label that looks `H` bars ahead is known only `H` bars later. If the last training bar is too close to the test window, its label holds prices from the test. Leaving such bars out is called **purging**. `GAP` adds some bars of extra room.

Inside that rule, a model can still lose what there was to predict in two ways:

- **Too few rows.** Prices are mostly noise. A model that saw few rows has learned some of the noise.
- **Old rows.** Markets change. A model that learned from rows before a change predicts a world that is gone.

A longer window helps with the first and hurts with the second.

## The decision

How far back does the model look, and how often does it learn again? These designs all work:

- **Long memory, seldom.** A window of fixed length slides along, and the model learns again after a few months. Few rows to read, and slow to notice a change.
- **Short memory, often.** The window holds much less, and the model learns every month. It forgets quickly, and it is always a little short of rows.
- **Grow and restart.** The window grows with every fold. When it is long enough, its older half is dropped at once. There is more to keep track of, which no test here counts.

**Shortcuts that fail:** training on all the history there is; training again after every bar; and a window so short that it hardly remembers anything.

## The floor

The material here is **rows**. The models in the test find 4 numbers. What can be predicted is a tenth as large as the noise around it. With 4 numbers and `m` rows, a model misses by about 4/m of the noise. So it loses about 4/m divided by 0.1 of what it could predict. For 1,000 rows that is 4 percent.

Now work out:

1. How many rows does a model need at the very least to lose no more than 66 percent? One such fit is the floor for the rows.
2. The market never changes, and at each bar you may use all the rows before it. What do you lose on average, from bar 250 to bar 4,000? That is the floor for the first loss.
3. The market changes every 600 bars, and only the rows since the change help. How much do you lose 60 bars after a change, and how much after 300? The test works out the average over all bars and shows it as the floor for the second loss.

Then predict the rows and both losses of your own design.

## The limits

| Cost | Limit | Who needs it |
|---|---|---|
| Training rows for 4,000 bars | 40,000 | the machine, which has one night for 1,000 ideas |
| Signal lost when the market never changes | 66 percent | the fund, which also pays for trading |
| Signal lost when it changes every 600 bars | 66 percent | the same fund, in a worse year |

**Question the requirement.** The first limit comes from the 1,000 ideas. What would you do with the rows if the fund tested only 100, and what else gets better when fewer ideas are tried?

## Your task

First the folds for given sizes:

```
python main.py splits BARS H TRAIN TEST GAP
```

`BARS` is a clean CSV from stage 1, sorted by date, with `n` bars numbered from 0. Only the bars `0 .. n - 1 - H` have a label.

1. Fold `k` = 0, 1, 2 and so on starts its test window at `s = TRAIN + k * TEST`, as long as `s <= n - 1 - H`.
2. The test window is `TEST` bars long, or shorter if the labels end first.
3. Bar `i` may be used for training only if `i + H + GAP <= s`.
4. Train on the last `TRAIN` of those bars, or on all of them if there are fewer. If there are none, leave the fold out but keep its number.
5. Print one line for each fold, with dates: `k train_first train_last test_first test_last`. If there are no folds, print nothing.

With 13 bars from 2024-01-01 on, `H = 3`, `TRAIN = 3`, `TEST = 2` and `GAP = 1`, fold 0 has nothing to train on, fold 1 has only two bars, and the last test window has one:

```
1 2024-01-01 2024-01-02 2024-01-06 2024-01-07
2 2024-01-02 2024-01-04 2024-01-08 2024-01-09
3 2024-01-04 2024-01-06 2024-01-10 2024-01-10
```

Then your own plan, in the same format:

```
python main.py plan BARS H GAP
```

1. You choose the sizes, and they may differ from fold to fold. The test uses `H = 5` and `GAP = 5`, with 300 and 4,000 bars.
2. Rule 3 above holds for every fold. A training window has at least 20 bars.
3. The first test window starts at bar 260 or earlier.
4. Each later test window starts right after the one before it. The last one ends at the last bar with a label.
5. The folds are numbered from 0 without a gap.

## How it is tested

The test compares the folds of `splits` with its own, for small cases, weekends and random sizes. It checks each line of `plan` against the five rules.

Then it invents markets. They are not real: a target is made of 4 inputs and noise, and in the second kind two of the 4 numbers change their sign every 600 bars. The test fits the same linear model on each of your training windows, on 30 markets of each kind, and compares it with the true numbers.

What it cannot see: real markets do not say when they change, they change by different amounts, and other models need other numbers of rows.

## Measure it, then break it

Run the tests and compare the three costs with your prediction. Then build a plan of a different kind and run again. The record needs the costs of both.

**Delete.** From one fold to the next, most rows in the window are the same. Which numbers could you keep, so that you add the new rows, take away the old ones and do not read the rest again? Look at this question again in stage 11, where you build such a model.

**Break it.** Make your window shorter until you fail the limit for the market that never changes. Then make it longer until you fail the other one. How much room lies between the two? Now suppose that the market changes every 100 bars. Use the arithmetic from the floor to say whether any plan could pass.

## How real systems decide

- **scikit-learn** grows the window: in `TimeSeriesSplit`, "successive training sets are supersets of those that come before them". `max_train_size` puts a limit on it, and `gap` leaves out bars before the test ([TimeSeriesSplit](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html)).
- **Qlib**, a research platform from Microsoft, offers both kinds, growing and sliding. Growing is the default, with a step of 40 ([gen.py](https://github.com/microsoft/qlib/blob/main/qlib/workflow/task/gen.py), `RollingGen`).
- **FreqAI**, part of a trading bot, slides a window of `train_period_days`. Its guide warns that learning again every 0.1 days over a test of 10 days means 100 models for each pair, and that this takes very long ([FreqAI: backtesting](https://github.com/freqtrade/freqtrade/blob/develop/docs/freqai-running.md)).

None of them chooses the length for you.

## Common mistakes

- Checking `i + GAP <= s` and forgetting `H`. The label then ends inside the test window.
- Letting the window of `splits` grow from bar 0 instead of keeping the last `TRAIN` bars.
- Starting the fold numbers of `splits` at 0 after folds were left out.
- Testing the last `H` bars, which have no label.

## Explain it back

1. How many times the floor did your two plans cost, in rows and in signal? What did the extra rows buy?
2. Why does the same window lose more in one market than in the other? Say how much of that is noise and how much is memory.
3. Another fund trains models with 40 numbers instead of 4. What happens to each of your three costs?
4. Why does `i + H <= s` already keep the test prices out of the training labels, and what is `GAP` still good for?
