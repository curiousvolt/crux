## What you are building

If you run 50 backtests on random noise and pick the winner, the winner's Sharpe ratio looks impressive purely because you picked the luckiest draw out of 50. In this final stage you implement the **Deflated Sharpe Ratio (DSR)** to adjust the best trial's Sharpe ratio for both **multiple testing** and **non-normal returns** (skewness and kurtosis).

## The idea

### The multiple-testing hurdle `SR0`

Suppose you test `N >= 2` strategy trials, each with the same number of period returns `T >= 3`. For each trial compute the **non-annualised** sample Sharpe ratio:

```
SR = mean / std   (with ddof=1)
```

Pick the best trial with the highest `SR` (keeping the **first** trial index on an exact tie). Let `V` be the sample variance (`ddof=1`) of all `N` trial Sharpe ratios.

If all `N` trials were drawn from pure skill-free noise with variance `V`, the expected **maximum** Sharpe ratio across `N` independent trials is approximated using the Euler-Mascheroni constant `g = 0.5772156649015329` and the standard normal inverse CDF `Z`:

```
SR0 = sqrt(V) * ((1 - g) * Z(1 - 1 / N) + g * Z(1 - 1 / (N * e)))
```

The more trials `N` you run (and the wider their Sharpe spread `sqrt(V)`), the higher the bar `SR0` the winner must clear.

### Adjusting for skewness and kurtosis

A strategy that wins by picking up small steady gains and taking occasional huge crashes has negative skewness and high kurtosis, which inflate the naive standard error of its Sharpe ratio. Using **population** central moments of the best trial's returns:

```
m2 = sum((x - mu)^2) / T
m3 = sum((x - mu)^3) / T
m4 = sum((x - mu)^4) / T

skew = m3 / m2^1.5
kurt = m4 / m2^2        (raw kurtosis, NOT excess kurtosis)
```

Notice a normal distribution has `skew = 0` and raw `kurt = 3`. The Deflated Sharpe Ratio is the probability that the best trial's true Sharpe ratio exceeds `SR0`:

```
dsr = Phi( (SR - SR0) * sqrt(T - 1) / sqrt(1 - skew * SR + (kurt - 1) / 4 * SR^2) )
```

where `Phi` is the standard normal CDF. In Python's standard library, `statistics.NormalDist()` provides both `inv_cdf` (`Z`) and `cdf` (`Phi`).

## Your task

Implement the `dsr` command:

```
python main.py dsr RETURNS
```

- `RETURNS` contains one line per trial, with space-separated finite period returns (`N >= 2` trials, all with the same length `T >= 3`, no trial with zero standard deviation). Ignore blank lines.
- Print exactly 5 ASCII lines with single spaces and 6 decimals for floating-point values:

```
trials N
best i
sharpe X
threshold X
dsr X
```

where `best i` is the **0-based line index** of the highest-Sharpe trial (first on a tie), `sharpe` is its non-annualised SR, `threshold` is `SR0`, and `dsr` is the deflated Sharpe probability. Avoid printing `-0.000000`.

### Worked example

`RETURNS` has `N = 2` trials of length `T = 4`:

```
0 0 0 4
-2 0 0 2
```

1. **Per-trial Sharpe ratios (`ddof=1`):**
   - Trial 0: `mean = 1`, deviations `[-1, -1, -1, 3]`, sum of squares `= 12`, `var = 12 / 3 = 4`, `std = 2`, `SR_0 = 1 / 2 = 0.500000`.
   - Trial 1: `mean = 0`, `var = 8 / 3`, `std > 0`, `SR_1 = 0.000000`.
   - Best trial is `i = 0` with `SR = 0.500000`.
2. **Variance across trials (`ddof=1`) and hurdle `SR0`:**
   - Mean of `[0.5, 0.0]` is `0.25`.
   - `V = ((0.5 - 0.25)^2 + (0.0 - 0.25)^2) / (2 - 1) = 0.125`, so `sqrt(V) = 0.353553`.
   - `1 - 1 / 2 = 0.5` -> `Z(0.5) = 0.0`.
   - `1 - 1 / (2 * e) = 0.816060` -> `Z(0.816060) = 0.900453`.
   - `SR0 = 0.353553 * ((1 - 0.577216) * 0.0 + 0.577216 * 0.900453) = 0.183761`.
3. **Population central moments of Trial 0 (`mu = 1`, `T = 4`):**
   - `m2 = (1 + 1 + 1 + 9) / 4 = 3.0`
   - `m3 = (-1 - 1 - 1 + 27) / 4 = 6.0`
   - `m4 = (1 + 1 + 1 + 81) / 4 = 21.0`
   - `skew = 6 / 3^1.5 = 2 / sqrt(3) = 1.154701`
   - `kurt = 21 / 9 = 7 / 3 = 2.333333` (raw kurtosis, not excess `-0.666667`)
4. **Denominator under the root and DSR:**
   - `1 - skew * SR + ((kurt - 1) / 4) * SR^2`
   - `= 1 - (2 / sqrt(3)) * 0.5 + ((4 / 3) / 4) * 0.25`
   - `= 1 - 0.577350 + 0.083333 = 0.505983`
   - `sqrt(0.505983) = 0.711325`
   - `z = (0.5 - 0.183761) * sqrt(3) / 0.711325 = 0.547742 / 0.711325 = 0.770030`
   - `dsr = Phi(0.770030) = 0.779359`

Output:

```
trials 2
best 0
sharpe 0.500000
threshold 0.183761
dsr 0.779359
```

## How it is tested

The test compares all 5 lines against an independent standard-library calculation within an absolute tolerance of `0.000002` (exact match for `trials` and `best`). Cases include the worked example, an exact tie on the highest Sharpe ratio (checking that `best` selects the first line index), identical Sharpe across all trials (`V = 0` so `threshold = 0`), fat-tailed skewed returns, a short series (`T = 3`) separating `ddof=1` from `ddof=0`, a high-trial sweep (`N = 25`, `T = 60`), and seeded random cases. All test inputs keep the expression under the square root positive.

## Common mistakes

- Setting `SR0 = 0` (skipping the multiple-testing penalty completely).
- Using **excess** kurtosis (`m4 / m2^2 - 3`) instead of **raw** kurtosis (`m4 / m2^2`) in the `(kurt - 1) / 4` term.
- Using population standard deviation (`ddof=0`) instead of sample standard deviation (`ddof=1`) for per-trial Sharpe ratios or for `V`.
- Using `ddof=1` inside `m2`, `m3`, `m4` when the formula specifies population central moments.
- Annualising the Sharpe ratio by `sqrt(252)` when this command expects period Sharpe ratios.
- Picking the last index instead of the first index on an exact tie, or printing a 1-based trial index.

## How real systems do it

Bailey and Lopez de Prado's 2014 paper The Deflated Sharpe Ratio adjusts a Sharpe ratio for the number of trials, the spread of the trial Sharpe ratios, the sample length, and the skewness and kurtosis of the returns. The formula takes N, the number of independent trials, as an input, so the count of variants you actually ran is what it needs; the paper also explains how to estimate N when trials are correlated. The expected maximum uses the Euler-Mascheroni constant, which this stage's formula includes. Leaving out the penalty makes the best of many variants look like a single careful test. The trade-off is that the correction is only as good as the trial count you recorded.

## Explain it back

In your own words: why does increasing the number of trials `N` raise the required hurdle `SR0` even if you never change the winning strategy's returns, and why does negative skewness lower the Deflated Sharpe Ratio? If a teammate tested 200 variants and reported only the best one, how would you explain the expected maximum to them, and what would the trial count N need to be?
