## The situation

A trading desk tries 1,000 ideas a year. Nearly all of them are noise: a model found a pattern in prices that moved by chance. Before anyone looks at an idea, a program must say `yes` or `no` to it.

- Every `yes` costs an analyst one week of study. There is one analyst, who works 50 weeks. So of 1,000 ideas that are noise, at most **50** may pass.
- A few ideas hold a real signal, and they pay for all the others. The desk accepts that it loses one in ten: of 1,000 real signals, at most **100** may be thrown away.

## The idea

First you need a model, and an honest score for it. A **decision tree** asks one question after another, such as "is `f1` below 0.5?", and predicts `0` or `1`. A deep tree can learn pure noise by heart. So cut the rows into 5 blocks in time order, and let each block be predicted by a tree that never saw it. For each row, write down a **hit**: `1` if the prediction was right, `0` if not.

Then comes the question of luck. A coin is also right half the time, and never exactly half. With `n` separate tosses, the share of hits moves around 0.5 with a standard deviation of `0.5 / sqrt(n)`.

But rows are often not separate. A label that looks 5 bars ahead shares 4 of those bars with the next label, and a slow prediction stays the same for days. One lucky week then makes a whole row of hits.

## The decision

How many hits are enough for a `yes`? These rules all work:

- **Count fewer rows.** Labels that look `H` bars ahead overlap, so treat `n` rows as `n / H` tosses. One line of code. It assumes the worst about the overlap.
- **Compare blocks of time.** Cut the hits into many blocks and see how much the blocks differ from each other. With few blocks the difference itself is a guess. It needs no theory about the overlap, which no test here can count as a gain.
- **Measure the overlap.** Work out from the hits how much each one repeats the ones before it, and allow for that much more luck. The most code, and it trusts an estimate.

Each rule also has a number: how far above one half you ask for. A low number lets noise through, and a high one throws signals away.

**Shortcuts that fail:** a fixed share such as 55 percent; treating all `n` rows as separate tosses; and keeping only one row out of every `H`.

## The floor

The material here is **separate rows**. Take the smaller load: 250 rows with `H = 1`, so each row is a toss of its own. Noise is right half the time. A real signal is right in 62 of 100 rows.

Draw a line: `yes` above it, `no` below. For separate rows, no other rule that reads the hits does better ([the lemma of Neyman and Pearson](https://en.wikipedia.org/wiki/Neyman%E2%80%93Pearson_lemma)). Now work out two floors:

1. Put the line where exactly 50 of 1,000 noise ideas pass. How many real signals fall below it?
2. Put it where exactly 100 of 1,000 real signals are lost. How much noise passes?

`statistics.NormalDist` does the arithmetic. Noise is `NormalDist(0.5, 0.5 / sqrt(250))`, and a real signal is `NormalDist(0.62, sqrt(0.62 * 0.38 / 250))`. `inv_cdf` finds a line and `cdf` tells you what lies below it. The test counts exact tosses, so its floors come out slightly lower. Write both floors and your prediction in the record.

For rows that overlap there is no floor this easy to prove, so the test shows none for the larger load.

## The limits

| Cost | Limit | Who needs it |
|---|---|---|
| Noise let through, of 1,000 | 50 | the analyst, who has 50 weeks |
| Real signals missed, of 1,000 | 100 | the desk, which lives on the few that work |

Both hold for two loads: 250 rows with `H = 1`, and 2,500 rows with `H = 5`.

**Question the requirement.** What does the first limit become if a second program could do the first two days of the analyst's week? And what if the desk tried 100 ideas a year, chosen with more care?

## Your task

**The classifier.**

```
python main.py predict TRAIN TEST
```

1. `TRAIN` is a CSV file with the header `f1,...,fk,y`, in time order, where `y` is `0` or `1`. `TEST` has only the `f` columns. Numpy and scikit-learn are allowed, and the test needs numpy.
2. Cut the rows of `TRAIN` into 5 blocks that follow each other. Predict each block with a model trained on the other four.
3. Print `signal yes` or `signal no`, by your own rule with `H = 1`. Then print `hits ` and one digit for each row of `TRAIN`.
4. Train once more on all of `TRAIN`, and print `0` or `1` for each row of `TEST`.

```
signal yes
hits 1101111011...
1
0
```

If you write the tree yourself: at each node try the features and some thresholds, and keep the split with the lowest **Gini impurity**. A group of `n` rows with `a` ones has the impurity `2 * (a/n) * (1 - a/n)`, and a split has the average of its two groups, weighted by their rows. Stop at a depth such as 8, or when a side would get fewer than 15 rows. Sort each feature once per node and count the ones as you go along. That keeps it fast.

**The gate.**

```
python main.py gate HITS
```

Each line of `HITS` is one idea: `H`, a space, and its hits in time order. Print `yes` or `no` for each line. `predict` must use the same rule.

```
1 1101111011...
5 0001111101...
```

## How it is tested

The test makes 2,000 rows in which `y` is 1 when `f1` lies between -0.5 and 0.5, with one label in ten turned around. No single split can find that. Your model must be right on 80 percent of new rows. Then it makes labels by tossing a coin, and checks that your hits are near one half, as they must be for rows that were held out.

For the decision it invents 2,000 ideas of each kind for both loads. A noise idea is a random price and a slow prediction that has nothing to do with it. For a real signal, each price move leans a little towards the prediction. No real prices are used.

What it cannot see: it knows which ideas are real, and a desk never does. It also takes each idea once. Trying 200 versions of one idea and showing the best is a different kind of luck, which stage 14 is about.

## Measure it, then break it

Run the tests. Compare the first two numbers with your floors, and explain the distance. Then build a rule of another kind and run again. The record needs the costs of both.

**Delete.** You could keep only rows whose labels do not overlap, and the theory gets easy. Try it and look at what it costs. What did the rows you deleted still know?

**Break it.** Most real signals are much weaker than 62 percent. Let one be right in 53 of 100 separate rows. How many rows do you need before both limits can hold? How many years of daily bars is that? Then write 1,000 ideas of 2,500 rows in which each toss of a coin is repeated 50 times, and give them `H = 50`. How many pass your gate?

## How real systems decide

- **The Diebold-Mariano test** compares two forecasts. In the R package `forecast`, it adds up how much the errors repeat over `h - 1` steps for a forecast `h` steps ahead ([DM2.R](https://github.com/robjhyndman/forecast/blob/master/R/DM2.R)).
- **scikit-learn** has `permutation_test_score`. It mixes the labels, 100 times by default, scores the model again each time, and counts how often chance does as well ([permutation_test_score](https://github.com/scikit-learn/scikit-learn/blob/main/sklearn/model_selection/_validation.py)). Mixing the rows one by one also destroys the overlap, so think about what it would say for `H = 5`.

## Common mistakes

- Scoring the model on rows it was trained on. Coin tosses then look like a signal.
- Using a linear model or a single split. Neither can find a band in the middle.
- Printing the hits in another order than the rows.
- Predicting `TEST` with the model of one block instead of one trained on all rows.
- Using one rule in `predict` and another one in `gate`.

## Explain it back

1. How many times the floor did your two rules cost for 250 rows? Which of the two mistakes did each of them prefer?
2. The larger load has ten times the rows. How many separate rows is it worth, judged by how far luck moves the share of hits?
3. A colleague always asks for 55 percent. Say for which number of rows that is too easy and for which it is too hard.
4. The analyst leaves and nobody replaces them. Which way do you move your number, and what does it cost the desk?
