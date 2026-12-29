## The situation

A model gives a fund a new opinion after every close: how much of its money should be in one asset. The opinion also shakes from day to day by several points, and that means nothing.

- **Costs.** Every trade costs 10 basis points of what is traded. The fund has set aside 2 percent of its money a year for that: **200 basis points**.
- **Distance.** Its investors were promised the result of the model. The price moves by about 2 percent on a normal day, and they accept a difference of 0.2 percent of the money. So the position may be **10 points** away from the model on average. One point is 1 percent of the money.
- **Orders.** A person checks every order by hand and has time for two a week: **104 a year**.

## The idea

The model's opinion is a probability `p` that the price goes up. It becomes a **target weight**: the share of the money that should be in the asset, below zero for a bet on a falling price.

What the fund really holds is its **weight**. The change of the weight from one day to the next is the **turnover**, and costs are paid on the turnover.

If the weight follows the target every day, the distance is zero, and the fund also pays for all the shaking. If it never moves, trading is free, and the investors get something that nobody promised them. Every day your program must ask: is today's change an opinion, or is it noise? It cannot know. It can only decide how much distance it accepts before it acts, and how far it goes then.

## The decision

When do you trade, and how far? These rules all work:

- **Leave a band, then trade to the target.** Do nothing while the weight is near the target. Once it is too far away, go all the way. Few orders, and each one follows the noise of its day.
- **Leave a band, then trade to its edge.** Go only as far as needed to be near enough again. Each order is small, and another one follows when the target moves on.
- **Leave a band, then go part of the way.** Go more than half of the distance and wait for tomorrow. Something between the two.

Then there is the width of the band. A wide one saves money and costs distance.

**Shortcuts that fail:** following the target every day; trading on a fixed day of the week; trading when the target has moved since yesterday; and going half of the way on every day.

## The floor

The material here is **turnover**. In the first run the opinion is +50 percent or -50 percent of the money. It is held for 23 days, then jumps to the other side, 32 times in 759 days. Work out the least turnover that any rule needs:

1. How much must be traded if the weight has to reach the opinion each time?
2. The weight may be 10 points away on average. If you knew all the days in advance, where would you stop on each side? How much does each jump then cost?
3. Turn that into basis points a year, with 252 days in a year and 10 basis points for each unit of turnover.

In the second run the opinion takes 40 days to go from one side to the other, and the test uses the same reasoning. The floor for the distance is 0, which a rule that trades daily reaches. The orders have no floor that is easy to prove, so none is shown.

Write down the floor and predict your costs.

## The limits

| Cost | Limit | Who needs it |
|---|---|---|
| Trading cost | 200 basis points a year | the fund, which has set aside 2 percent |
| Distance from the target | 10 points on average | the investors, who were promised the model |
| Orders | 104 a year | the person who checks each one |

**Question the requirement.** One of these limits would be gone if a program checked the orders. Which design would you then look at again, and what would you want that program to stop?

## Your task

```
python main.py size BARS SIGNALS MAXPOS COST
```

`BARS` is a clean CSV from stage 1. `SIGNALS` has lines `date p` in any order, at most one for each date. `MAXPOS` is the largest weight, and `COST` is in basis points.

For every bar `t` except the last two:

1. `target = max(-1, min(1, 2 * p - 1)) * MAXPOS`. Without a signal for that date, the target is 0.
2. `weight` is your decision. It starts at 0 before the first bar, stays between `-MAXPOS` and `MAXPOS`, and depends only on what is known at the close of bar `t`.
3. `turnover = abs(weight - weight of the bar before)`.
4. The order is filled at the open `o[t + 1]`, and the weight is held until the open `o[t + 2]`. So `net = weight * (o[t + 2] / o[t + 1] - 1) - COST / 10000 * turnover`.
5. Print `date target weight turnover net` with 6 decimals, and never `-0.000000`.

At the end print `total_return`, the product of all `1 + net` minus 1, and `total_turnover`, the sum. With fewer than 3 bars both are 0.

Here `MAXPOS` is 0.8, `COST` is 25, and the opens are 100, 100, 110, 104.5 and 106.59. The signals are 0.75 for the first day and 0.25 for the third. The weights come from a rule that did nothing on the second day:

```
2024-01-02 0.400000 0.400000 0.400000 0.039000
2024-01-03 0.000000 0.400000 0.000000 -0.020000
2024-01-04 -0.400000 -0.400000 0.800000 -0.010000
total_return 0.008038
total_turnover 1.200000
```

## How it is tested

The test works out every target itself. It checks that turnover, net return and the two sums follow from the weights that you print. It also cuts the files off at a day and runs again: the lines up to that day must not change.

Then come the two runs. Both signals are invented. In the first the opinion jumps every 23 days and shakes by about 8 points a day. In the second it turns slowly, over 40 days, stays for 60, and shakes by about 4 points.

What it cannot see: a real weight also moves by itself when the price moves, a large order moves the price, and nobody knows in advance how much a signal shakes. The returns in these runs are chance and say nothing about whether a strategy earns money.

## Measure it, then break it

Run the tests and compare the six numbers with your prediction. Then change the rule, not only the width of the band, and run again. The record needs the costs of both designs.

**Delete.** Look through your orders for the smallest ones. Stop sending them, run again, and see which cost pays for it.

**Break it.** Make the band wider step by step. Which run catches you first, and with which cost? Then write a `SIGNALS` file that ends after 30 days, for 100 bars. The target is 0 from then on. What does your rule still hold on the last day, and would the investors accept it?

## How real systems decide

- **pysystemtrade**, a system for trading futures, calls the band a buffer. One of its two methods trades to the best position when that is more than 10 percent away. The other trades "to the nearest edge of the buffer". Its author writes that this "further reduces transaction costs" ([guide](https://github.com/robcarver17/pysystemtrade/blob/master/docs/backtesting.md#buffering-and-position-inertia)).
- **Qlib** limits the orders instead: its `TopkDropout` strategy replaces a fixed number of stocks on each trading day, and can hold every stock for a least number of days ([signal_strategy.py](https://github.com/microsoft/qlib/blob/main/qlib/contrib/strategy/signal_strategy.py)).
- **PyPortfolioOpt** has no band. It adds 10 basis points for each unit of turnover to what it minimises, so a small change must pay for itself ([objective_functions.py](https://github.com/robertmartin8/PyPortfolioOpt/blob/master/pypfopt/objective_functions.py), `transaction_cost`).

## Common mistakes

- Charging costs on the weight instead of on its change.
- Forgetting to subtract the costs.
- Using `o[t + 1] / o[t] - 1`. That move is over before the order is filled.
- Comparing today's target with yesterday's target instead of with the weight you hold.
- Refusing signals for the last two bars. They are allowed, and not traded.

## Explain it back

1. How many times the floor did each of your designs cost when the opinion jumped? How much of that was noise?
2. Your two designs spend different things. Name what each one saves, and who gets the bill.
3. Costs fall from 10 basis points to 1. Which limit is now the first one you meet, and what do you change?
4. A rule works well when the opinion jumps and loses the target when it drifts. What does that rule look at, and what should it look at?
