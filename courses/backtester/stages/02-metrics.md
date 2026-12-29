## What you are building

A strategy's profit number alone tells you almost nothing. Making 50 percent with wild 80 percent swings is very different from making 50 percent smoothly. In this stage you read an equity curve (your portfolio value over time) and compute four standard performance metrics: total return, annualized volatility, Sharpe ratio, and maximum drawdown.

## The idea

### Simple period returns

Suppose your equity series is `e[0], e[1], ..., e[n - 1]`. Each step from day `i - 1` to day `i` has a **simple return**:

```
r[i] = (e[i] - e[i - 1]) / e[i - 1]
```

This is equivalent to `e[i] / e[i - 1] - 1`. With `n` equity values you get `n - 1` period returns. Because the input always has at least 3 equity values, you always have at least 2 returns, which is the minimum needed for sample standard deviation.

### Total return

Total return is the overall percentage change from the very first equity value to the very last:

```
total_return = (e[-1] - e[0]) / e[0]
```

Equivalently, `e[-1] / e[0] - 1`. Notice it is a fraction, not multiplied by 100 (`0.250000` means +25 percent, `-0.500000` means -50 percent).

### Annualized volatility and Sharpe ratio

Let `mean` be the average of the period returns and `std` be the **sample standard deviation** (`ddof = 1`, dividing by `len(returns) - 1`, which is what Python's `statistics.stdev` computes).

To compare daily strategies on an annual scale, this stage uses 252 trading days per year, a convention for daily data. Because variance adds across independent days, standard deviation scales by `sqrt(252)`:

- `volatility = std * sqrt(252)`
- `sharpe = (mean / std) * sqrt(252)` (with risk-free rate `0`)

Notice that when returns are constant (for example, equity stays flat at `100` or grows by exactly 10 percent every single day), floating-point rounding can leave `std` around `1e-16` instead of exact `0.0`. Dividing by `1e-16` would explode the Sharpe ratio to nonsense. So treat any `std < 1e-12` as zero, outputting `0.000000` for both `volatility` and `sharpe`.

### Maximum drawdown

Drawdown at any point measures how far equity has fallen from its highest value seen **so far** (the running peak), expressed as a **positive fraction** of that peak:

```
peak = max(peak, e[i])
drawdown = (peak - e[i]) / peak
```

Maximum drawdown is the largest such fraction across the whole curve. Measuring as a fraction of the running peak matters: a drop from `100` to `50` is a 0.50 (50 percent) drawdown, which is worse than a drop from `1000` to `700` (0.30, or 30 percent), even though `$300` is larger than `$50`.

## Your task

Implement the `metrics` command:

```
python main.py metrics IN
```

`IN` contains one equity value per line (all strictly greater than 0, at least 3 lines). Compute the four metrics and print exactly four lines in this order, each formatted to 6 decimal places:

```
total_return X
volatility X
sharpe X
max_drawdown X
```

Rules summary:

- Simple period returns: `(e[i] - e[i - 1]) / e[i - 1]`.
- Sample standard deviation (`ddof=1`).
- `volatility = std * sqrt(252)`.
- `sharpe = (mean / std) * sqrt(252)`, risk-free rate `0`.
- If `std < 1e-12`, treat `std` as `0`: both `volatility` and `sharpe` are `0.000000`.
- `max_drawdown` is a positive fraction of the running peak (`0.000000` if equity never falls).

### Worked example

Given equity values:

```
100
120
96
105.6
```

- Period returns: `[0.20, -0.20, 0.10]` (since `96 / 120 - 1 = -0.20` and `105.6 / 96 - 1 = 0.10`).
- `total_return`: `105.6 / 100 - 1 = 0.056000`.
- `mean`: `(0.20 - 0.20 + 0.10) / 3 = 1 / 30`.
- Sum of squared deviations: `(1/6)^2 + (-7/30)^2 + (1/15)^2 = 78 / 900 = 13 / 150`.
- Sample variance (`ddof=1`, divide by `3 - 1 = 2`): `13 / 300`, so `std` is about `0.208167`.
- `volatility`: `0.208167 * sqrt(252) = 3.304542`.
- `sharpe`: `(1 / 30) / 0.208167 * sqrt(252) = 2.541956`.
- Running peaks: `100, 120, 120, 120`. Drawdowns: `0, 0, 24/120 = 0.20, 14.4/120 = 0.12`.
- `max_drawdown`: `0.200000`.

Output:

```
total_return 0.056000
volatility 3.304542
sharpe 2.541956
max_drawdown 0.200000
```

## How it is tested

The test checks your output format (four exact keys in order, each with 6 digits after the decimal point) and allows an absolute error of `0.000002` per metric. It tests the worked example above, the minimum 3-line input, flat equity, constant percentage growth (both rising and falling, where `std` is near `1e-16` and must be treated as zero), a curve where an earlier smaller-dollar dip is a larger percentage drawdown than a later dip, an unrecovered final drawdown, very small positive equity values, and multiple randomly generated equity curves of different lengths from a fixed seed.

## Common mistakes

- Using population standard deviation (`ddof=0`, `statistics.pstdev`, or dividing by `len(returns)`) instead of sample standard deviation (`ddof=1`, `statistics.stdev`, dividing by `len(returns) - 1`).
- Forgetting to multiply `volatility` or `sharpe` by `sqrt(252)`, or multiplying by `252` instead of `sqrt(252)`.
- Printing `max_drawdown` as a negative number (like `-0.100000`) instead of a positive fraction (`0.100000`).
- Comparing only the final equity against the all-time high instead of tracking the worst drop from the running peak at every step.
- Measuring drawdown in dollars (`peak - e`) instead of as a fraction (`(peak - e) / peak`).
- Checking `std == 0` instead of `std < 1e-12`, causing tiny floating-point noise on constant-return curves to produce a huge bogus Sharpe ratio.
- Using log returns (`math.log(e[i] / e[i - 1])`) instead of simple returns.

## How real systems do it

Performance reports from backtesting tools usually show the same four numbers, but they differ in details such as whether the risk-free rate is subtracted and how many days make a year. The `sqrt(252)` scaling assumes each day's return is independent of the others and has the same spread every day. Real returns often break both assumptions, with fat tails and clustered losses, so a Sharpe ratio can look better than the risk really was. That is why later stages add a correction for how many trials were run and for skew and kurtosis.

## Explain it back

In your own words: why do we scale daily volatility by `sqrt(252)` rather than `252`, and why does a constant 10 percent daily return curve need the `std < 1e-12` guard in floating-point arithmetic? Which assumption behind `sqrt(252)` would fail first on a strategy that sells insurance against crashes?
