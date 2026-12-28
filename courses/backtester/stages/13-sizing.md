## What you are building

A classifier outputs a probability `p`, not a portfolio. In this stage you translate daily probability signals into **target position weights**, compute the **turnover** required to move from yesterday's position to today's, deduct **transaction costs** in basis points, and compound the resulting **net returns**.

## The idea

### From probability to position weight

Given a probability `p` in `[0, 1]` that the next holding period goes up:

- `p = 0.5` means no conviction -> weight `0`.
- `p = 1.0` means maximum long conviction -> weight `+MAXPOS`.
- `p = 0.0` means maximum short conviction -> weight `-MAXPOS`.

Mapping linearly and clamping to `[-1, 1]` before scaling by `MAXPOS > 0` gives:

```
weight = max(-1, min(1, 2 * p - 1)) * MAXPOS
```

If there is no signal for a decision date, target weight is `0` (flat).

### Timing, turnover, and costs

Match the honest event-loop timing from stage 3:

- You observe bar `t`'s close and decide `weight[t]`.
- Your order executes at bar `t + 1`'s **open** `o[t + 1]`.
- You hold until the next rebalance at bar `t + 2`'s **open** `o[t + 2]`, so the gross holding-period return is `o[t + 2] / o[t + 1] - 1`.
- Therefore decision bars run from `t = 0` to `n - 3` (inclusive). The last two bars do not have an `o[t + 2]`.
- Your **turnover** on bar `t` is the size of the trade needed to rebalance from the previous weight (starting at `0`):

```
turnover = abs(weight - previous_weight)
```

Notice that holding the same weight (`weight == previous_weight`) costs **zero** turnover, while flipping from `+0.5` to `-0.5` costs `1.0` turnover.

- With cost `COST >= 0` in basis points (`1 bp = 1 / 10000`), the net return for bar `t` is:

```
net = weight * (o[t + 2] / o[t + 1] - 1) - (COST / 10000) * turnover
```

Total return compounds across all decision bars, and total turnover sums all turnovers:

```
total_return = prod(1 + net) - 1
total_turnover = sum(turnover)
```

## Your task

Implement the `size` command:

```
python main.py size BARS SIGNALS MAXPOS COST
```

- `BARS` is a clean stage 1 CSV (`date,open,high,low,close,volume`) sorted by `date` ascending.
- `SIGNALS` is a text file with lines `date p` (`p` in `[0, 1]`, dates from `BARS`, at most one per date, in any order; ignore blank lines). Signals on the last two bars are valid inputs but are not traded.
- `MAXPOS` is a finite number `> 0`; `COST` is a finite number `>= 0` in basis points.
- For each decision bar `t = 0 .. n - 3`, print one ASCII line with single spaces and 6 decimal places:

```
date weight turnover net
```

- Then print two summary lines (6 decimal places):

```
total_return X
total_turnover X
```

- If `n < 3`, print only `total_return 0.000000` and `total_turnover 0.000000`.
- Avoid printing `-0.000000`.

### Worked example

Parameters: `MAXPOS = 0.8`, `COST = 25` (25 bps = `0.0025`).

`BARS` (5 rows, so decision bars are `t = 0, 1, 2`):

| `t` | `date` | `open` |
|---|---|---|
| 0 | `2024-01-02` | `100.00` |
| 1 | `2024-01-03` | `100.00` |
| 2 | `2024-01-04` | `110.00` |
| 3 | `2024-01-05` | `104.50` |
| 4 | `2024-01-08` | `106.59` |

`SIGNALS` (unsorted, missing `2024-01-03`):

```
2024-01-04 0.25
2024-01-02 0.75
```

Step through each decision bar (starting with `previous_weight = 0`):

1. **`t = 0` (`2024-01-02`), `p = 0.75`:**
   - `weight = (2 * 0.75 - 1) * 0.8 = 0.50 * 0.8 = 0.400000`
   - `turnover = |0.40 - 0.00| = 0.400000`
   - `fwd_ret = 110.00 / 100.00 - 1 = 0.10`
   - `net = 0.40 * 0.10 - 0.0025 * 0.40 = 0.04 - 0.001 = 0.039000`
2. **`t = 1` (`2024-01-03`), no signal:**
   - `weight = 0.000000`
   - `turnover = |0.00 - 0.40| = 0.400000`
   - `fwd_ret = 104.50 / 110.00 - 1 = -0.05`
   - `net = 0.00 * (-0.05) - 0.0025 * 0.40 = -0.001000`
3. **`t = 2` (`2024-01-04`), `p = 0.25`:**
   - `weight = (2 * 0.25 - 1) * 0.8 = -0.50 * 0.8 = -0.400000`
   - `turnover = |-0.40 - 0.00| = 0.400000`
   - `fwd_ret = 106.59 / 104.50 - 1 = 0.02`
   - `net = (-0.40) * 0.02 - 0.0025 * 0.40 = -0.008 - 0.001 = -0.009000`

Totals:

- `equity = 1.039 * 0.999 * 0.991 = 1.037961 * 0.991 = 1.028619351`
- `total_return = 1.028619351 - 1 = 0.028619`
- `total_turnover = 0.40 + 0.40 + 0.40 = 1.200000`

Output:

```
2024-01-02 0.400000 0.400000 0.039000
2024-01-03 0.000000 0.400000 -0.001000
2024-01-04 -0.400000 0.400000 -0.009000
total_return 0.028619
total_turnover 1.200000
```

## How it is tested

The test checks every printed line and both summary lines within an absolute tolerance of `0.000002`. Cases cover the worked example, empty `BARS`, too few bars (`n = 2`), an empty `SIGNALS` file, repeated extreme signals (`p = 0.0, 0.5, 1.0`) verifying zero turnover when holding, signals placed on the last two bars, zero cost with leverage (`MAXPOS = 2`), high cost (`100` bps), and 40 random bars with shuffled partial signals.

## Common mistakes

- Forgetting to subtract `COST / 10000 * turnover` from `net`.
- Using `o[t + 1] / o[t] - 1` instead of `o[t + 2] / o[t + 1] - 1`. The first version earns the move from `o[t]` to `o[t + 1]`, which happens before your order can fill at `o[t + 1]`, so it books profit the strategy could never have captured.
- Defining turnover as `abs(weight)` instead of `abs(weight - previous_weight)`, which charges trading costs even when holding an unchanged position.
- Dividing `COST` by `100` instead of `10000` (confusing percent with basis points).
- Computing `total_return` as `sum(net)` instead of compounding `prod(1 + net) - 1`.
- Rejecting valid `SIGNALS` lines whose date is one of the last two bars in `BARS`.

## How real systems do it

Real portfolios turn signals into weights and then scale them, for example with a volatility target, so a volatile asset gets a smaller weight. Turnover is often penalised directly, or a no-trade band keeps a position fixed unless the target moves by a set amount, which cuts costs. Costs are charged on the change in weight, which is why jittery signals are expensive even when they are right on average. The trade-off is that bands and penalties reduce trading costs but can also delay good trades.

## Explain it back

In your own words: why does rebalancing on `weight[t]` use `o[t + 2] / o[t + 1] - 1` instead of `o[t + 1] / o[t] - 1`, and why does high-turnover signal jitter erode profitability even when raw accuracy looks slightly above 50 percent? Why can a signal that is right on average still lose money once turnover costs are charged on each change of weight?
