## What you are building

Before a model can predict future returns, it needs input features computed from past prices. The easiest way to ruin a backtest is to let a feature peek even one bar ahead, through a centered moving average, a full-series standard deviation, or a shifted return column. In this stage you compute four strictly **causal** (past-only) rolling features from price bars and verify that deleting future bars never changes earlier rows.

## The idea

### Causality and truncation invariance

A feature computed at the close of bar `t` may only read values from bars `0, 1, ..., t`. It must never touch `t + 1` or later.

There is a simple, airtight test for causality: **truncation invariance**. Run your feature script on the full file `BARS`, then cut off the tail of `BARS` and run it again. Every row that appears in the shorter run must match the corresponding row of the full run **character for character**.

Global statistics violate this silently. If you standardize returns by the full dataset's mean or standard deviation, or compute a centered rolling mean like `c[t-4..t+5]`, every earlier row changes the moment new bars arrive. In live trading those future bars do not exist, so the model sees numbers it can never reproduce.

### Four trailing features

Let `c[t]` be the close of bar `t`, counting from `0`. First define the 1-bar simple return for `t >= 1`:

```
ret1[t] = c[t] / c[t - 1] - 1
```

For every bar `t >= 10`, compute:

- **`ret1`**: `c[t] / c[t - 1] - 1` (1-bar return ending at bar `t`).
- **`mom5`**: `c[t] / c[t - 5] - 1` (5-bar momentum ending at bar `t`).
- **`vol10`**: sample standard deviation (`ddof = 1`, dividing by `10 - 1 = 9`) of the ten `ret1` values for bars `t - 9 .. t`.
- **`sma_gap`**: `c[t] / mean(c[t - 9 .. t]) - 1` (percentage distance from the trailing 10-bar simple moving average).

Notice why the first output bar is `t = 10` (the 11th bar): `ret1[t - 9]` at `t = 10` is `ret1[1] = c[1] / c[0] - 1`, which needs bar `0`. If `BARS` has fewer than 11 bars, no bar has 10 trailing returns, so print nothing.

You can write this using only the Python standard library (`statistics.stdev` and `statistics.fmean`), or use NumPy or pandas if you prefer, just make sure every rolling window is trailing and no call looks into the future.

## Your task

Implement the `features` command:

```
python main.py features BARS
```

- `BARS` is a clean stage 1 CSV (`date,open,high,low,close,volume`) sorted by `date` ascending.
- For each bar `t >= 10`, print one ASCII line with single spaces and 6 decimal places for every number:

```
date ret1 mom5 vol10 sma_gap
```

- If `BARS` has fewer than 11 bars, print nothing and exit with code 0.
- Avoid printing `-0.000000`: clamp values with `abs(x) < 1e-12` to `0.0`.

### Worked example

Suppose `BARS` has 12 consecutive bars (`2024-01-01` to `2024-01-12`) with closes:

```
t =  0..9 : 100.00  (ten flat closes)
t = 10    : 110.00
t = 11    : 121.00
```

The 1-bar returns `ret1[1..11]` are nine `0.0`s followed by `110 / 100 - 1 = 0.1` and `121 / 110 - 1 = 0.1`.

1. **Bar `t = 10` (`2024-01-11`, `c[10] = 110.00`)**:
   - `ret1`: `110 / 100 - 1 = 0.100000`.
   - `mom5`: `c[10] / c[5] - 1 = 110 / 100 - 1 = 0.100000`.
   - `vol10`: sample std of `[0, 0, 0, 0, 0, 0, 0, 0, 0, 0.1]`. Mean is `0.01`. Sum of squared deviations is `9 * 0.0001 + 0.0081 = 0.009`. Divide by `9` (`ddof = 1`) to get `0.001`. `sqrt(0.001) = 0.031623`.
   - `sma_gap`: mean of `c[1..10]` is `(9 * 100 + 110) / 10 = 101.0`. `110 / 101 - 1 = 9 / 101 = 0.089109`.
2. **Bar `t = 11` (`2024-01-12`, `c[11] = 121.00`)**:
   - `ret1`: `121 / 110 - 1 = 0.100000`.
   - `mom5`: `c[11] / c[6] - 1 = 121 / 100 - 1 = 0.210000`.
   - `vol10`: sample std of `[0, 0, 0, 0, 0, 0, 0, 0, 0.1, 0.1]`. Mean is `0.02`. Sum of squared deviations is `8 * 0.0004 + 2 * 0.0064 = 0.016`. Divide by `9` to get `0.016 / 9`. `sqrt(0.016 / 9) = 0.042164`.
   - `sma_gap`: mean of `c[2..11]` is `(8 * 100 + 110 + 121) / 10 = 103.1`. `121 / 103.1 - 1 = 179 / 1031 = 0.173618`.

Output:

```
2024-01-11 0.100000 0.100000 0.031623 0.089109
2024-01-12 0.100000 0.210000 0.042164 0.173618
```

## How it is tested

The test checks exact dates, exact line counts, exact 6-decimal formatting (with `vol10 >= 0`), and allows an absolute error of `0.000002` per number. Scenarios include the worked example, empty/1-bar/10-bar inputs (printing nothing), the minimum 11-bar input, flat prices (checking there is no `-0.000000`), alternating closes with weekend gaps, and a seeded 60-bar run. It also runs `features` on truncated prefixes of `11`, `15`, `30`, and `45` bars from the 60-bar file and asserts that earlier lines are **identical** to the full run.

## Common mistakes

- Using population standard deviation (`ddof = 0`, `statistics.pstdev`, or NumPy's default `np.std`) instead of sample standard deviation (`ddof = 1`, `statistics.stdev`, or pandas' default `.std()`).
- Computing `vol10` across the entire return series instead of the 10-bar trailing window `t - 9 .. t`, leaking future volatility.
- Using a centered rolling window (such as `center=True` in pandas) for `sma_gap`, leaking future closes.
- Using 9 bars (`t - 8 .. t`) or 11 bars (`t - 10 .. t`) instead of the exact 10 bars `t - 9 .. t` (note `returns[t - 9 : t + 1]` in Python slicing).
- Starting output at `t = 9` (the 10th bar), where only 9 prior returns exist.
- Printing `-0.000000` for `vol10` or zero-change bars.

## How real systems do it

Production feature pipelines are built so that each row uses only the data that was known at its time, often with as-of joins that take the latest value before a timestamp. The truncation test in this stage applies the same rule: a feature at bar t must not change when later bars are removed. Pandas rolling windows are trailing by default, which matches this rule, while a centred window or a full-sample mean silently breaks it. The trade-off is that point-in-time correctness costs extra storage and care, and most feature leaks come from one careless window.

## Explain it back

In your own words: why does passing a truncation check catch look-ahead bugs that a single eyeball review of rolling-window code often misses, and what is the difference between `ret1` and `vol10` at bar `t = 10` in terms of which earlier closes they need?
