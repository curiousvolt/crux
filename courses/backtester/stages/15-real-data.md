## What you are building

Every earlier stage solved one isolated piece of an honest backtest. In this final stage you wire them together into a single **end-to-end pipeline** that tunes ridge regression strictly on development data with purged walk-forward validation, reports the **Deflated Sharpe Ratio (DSR)** across all tested `ALPHA` values, locks the chosen model before looking at the holdout period, and runs on **real daily BTCUSDT spot bars** downloaded from Binance.

No profit is required on real data. The goal is a pipeline that cannot cheat.

## The idea

### Separate development from holdout with a purge

Given zero-indexed clean bars sorted ascending (`0 .. n - 1`) and a cutoff date `HOLDOUT`:

- **Features** `x(t)` are the four unscaled stage 8 features `(ret1, mom5, vol10, sma_gap)` for `t >= 10`.
- **Target** `y(t) = c[t + 1] / o[t + 1] - 1` (the stage 9 label with `H = 1`). Because it depends on bar `t + 1`'s close, `y(t)` is not known until the close of bar `t + 1`.
- **Development decision bars** `D`: all `t >= 10` where `t + 2` exists and `date[t + 2] < HOLDOUT`. Notice that `x(t)`, `y(t)`, and the execution return `o[t + 2] / o[t + 1] - 1` all finish strictly before `HOLDOUT`.
- **Holdout decision bars** `H`: all `t >= 10` where `t + 2` exists and `date[t] >= HOLDOUT`.

Bars with `date[t] < HOLDOUT` and `date[t + 2] >= HOLDOUT` belong to neither set, leaving a clean boundary so nothing on or after `HOLDOUT` can leak into development selection or DSR.

### Purged walk-forward selection on development data

Walk forward over `D` (in ascending order) using test blocks:

```
block = D[TRAIN + k * TEST : TRAIN + (k + 1) * TEST]   for k = 0, 1, ... while non-empty
```

Let `s = block[0]` be the first bar index of the block. A training bar `i` in `D` has a known label `y(i)` at decision time `s` only when `i + 1 <= s` (never `i <= s`, because `y(s)` uses `c[s + 1]`). Take the **last** `TRAIN` bars of `D` satisfying `i + 1 <= s` (fewer if fewer exist; skip the block if none exist).

Fit stage 11 ridge regression with `ALPHA` on that training set and predict every bar in `block`. Concatenate all predicted bars across blocks in order and convert predictions into binary long-or-flat weights starting with `previous = 0` at the first predicted bar:

```
w = 1 if prediction > 0 else 0
net(t) = w * (o[t + 2] / o[t + 1] - 1) - (COST / 10000) * abs(w - previous)
```

For each `ALPHA`:

- Compute its non-annualised development Sharpe ratio `mean / std` (`ddof=1`), or `0` if `std == 0`.
- Pick `chosen` as the `ALPHA` with the highest development Sharpe ratio (keeping the **first** given on an exact tie).
- Compute `dsr` with your stage 14 DSR function using the development `net` series of all `ALPHA` values as the trials.

### Frozen holdout evaluation

Once `chosen` is locked, fit **one** ridge model with the chosen `ALPHA` on the last `TRAIN` development bars `i` in `D` with `i + 1 <= s0`, where `s0` is the first holdout decision bar. Do **not** refit during the holdout. Predict all holdout decision bars, starting `previous = 0` again, deduct `COST` basis points per unit of turnover, and report:

- `test_bars`: number of holdout decision bars.
- `test_return`: compounded return `prod(1 + net) - 1`.
- `test_turnover`: sum of `abs(w - previous)`.

## Your task

Implement the `pipeline` command:

```
python main.py pipeline BARS HOLDOUT COST TRAIN TEST ALPHA ALPHA [ALPHA ...]
```

- `BARS` is a clean stage 1 CSV (`date,open,high,low,close,volume`) sorted by date ascending.
- `HOLDOUT` is a date in `YYYY-MM-DD` format.
- `COST` is a finite number `>= 0` in basis points.
- `TRAIN` and `TEST` are integers `>= 1`.
- Two or more `ALPHA` values are given, each a finite number `> 0`.
- Print these ASCII lines in exact order, with single spaces and 6 decimals for floating-point values (never printing `-0.000000`):

```
alpha A dev_sharpe X
...
chosen A
dsr X
test_bars N
test_return X
test_turnover X
```

Print every `A` **exactly as given on the command line** (for example, keep `0.10` as `0.10`, not `0.1`).

### Worked example

Consider 21 daily bars (`t = 0 .. 20`, dates `2024-01-01` to `2024-01-21`) with:

- `HOLDOUT = 2024-01-18` (bar `t = 17`), `COST = 10` bps (`0.001`), `TRAIN = 2`, `TEST = 1`, and `ALPHAS = 0.0001 1`.
- Closes are `100.00` for `t = 0 .. 10` and `110.00` for `t = 11 .. 20`.
- Opens are `100.00` for `t = 0 .. 10`, then `110.00, 100.00, 100.00, 120.00, 108.00, 118.80, 110.00, 110.00, 121.00, 108.90` for `t = 11 .. 20` (with valid `high`/`low` bracketing each bar).

1. **Split bars:**
   - Development `D`: `t >= 10` with `date[t + 2] < 2024-01-18` -> `D = [10, 11, 12, 13, 14]`.
   - Purged boundary: `t = 15` and `t = 16` are in neither set.
   - Holdout `H`: `t >= 10` with `date[t] >= 2024-01-18` and `t + 2 <= 20` -> `H = [17, 18]` (`test_bars = 2`).
2. **Stage 8 features `x(t)` and stage 9 labels `y(t) = c[t+1]/o[t+1] - 1`:**
   - `t = 10`: `x = (0, 0, 0, 0)`, `y = 110/110 - 1 = 0.000000`.
   - `t = 11`: `x = (0.100000, 0.100000, 0.031623, 0.089109)`, `y = 110/100 - 1 = 0.100000`.
   - `t = 12`: `x = (0, 0.100000, 0.031623, 0.078431)`, `y = 110/100 - 1 = 0.100000`.
   - `t = 13`: `x = (0, 0.100000, 0.031623, 0.067961)`, `y = 110/120 - 1 = -0.083333`.
   - `t = 14`: `x = (0, 0.100000, 0.031623, 0.057692)`, `y = 110/108 - 1 = 0.018519`.
3. **Walk-forward blocks** (`D[2:3] = [12]`, `D[3:4] = [13]`, `D[4:5] = [14]`):
   - Forward open-to-open returns `o[t+2]/o[t+1] - 1`: `t=12 -> +0.20`, `t=13 -> -0.10`, `t=14 -> +0.10`.
   - Block `k = 0` (`s = 12`, train `[10, 11]`): both `ALPHA` values predict `> 0` -> `w(12) = 1`.
   - Block `k = 1` (`s = 13`, train `[11, 12]`): both targets are `+0.10`, so both `ALPHA` values predict `+0.10` -> `w(13) = 1`.
   - Block `k = 2` (`s = 14`, train `[12, 13]`): only `sma_gap` differs between `t = 12, 13, 14` (`0.078431`, `0.067961`, `0.057692`). Weakly regularised `0.0001` follows the drop from `+0.10` to `-0.083333` and predicts `-0.087785 <= 0` (`w(14) = 0`), while heavily regularised `1` shrinks the slope near zero and stays near the mean `+0.008318 > 0` (`w(14) = 1`).
4. **Development net returns, Sharpes, and DSR (`COST = 0.001`):**
   - `alpha = 0.0001` (weights `[1, 1, 0]`): nets `[0.199, -0.100, -0.001]`, mean `0.032667`, sample std `0.152317`, `dev_sharpe = 0.214466`.
   - `alpha = 1` (weights `[1, 1, 1]`): nets `[0.199, -0.100, 0.100]`, mean `0.066333`, sample std `0.152317`, `dev_sharpe = 0.435497`.
   - `chosen = 1`.
   - Stage 14 DSR across the two series (`T = 3`, `N = 2`, `SR0 = 0.081234`, `skew = -0.386223`, raw `kurt = 1.500000`): `dsr = 0.676848`.
5. **Holdout (`s0 = 17`, train `[13, 14]`, `alpha = 1`):**
   - `y_mean = (-0.083333 + 0.018519) / 2 = -0.032407`, and `alpha = 1` shrinks the slope near zero, so both `t = 17` and `t = 18` predict negative (`w = 0`, `w = 0`).
   - `test_bars = 2`, `test_return = 0.000000`, `test_turnover = 0.000000`.

Output:

```
alpha 0.0001 dev_sharpe 0.214466
alpha 1 dev_sharpe 0.435497
chosen 1
dsr 0.676848
test_bars 2
test_return 0.000000
test_turnover 0.000000
```

## How it is tested

The test compares every line against an independent standard-library implementation within a tolerance of `0.00001` (exact string match for `alpha` and `chosen`, exact integer for `test_bars`):

1. **Generated bars** seeded from `ctx.rng` across multiple `TRAIN`, `TEST`, `COST`, and `HOLDOUT` values, including non-divisible block sizes, exact command-line `ALPHA` formatting (such as `0.10` and `1.00`), zero cost, and regime-shift cases where the `ALPHA` that wins on holdout is **not** the one that wins on development.
2. **Holdout leak check**: only bars on or after `HOLDOUT` are mutated sharply; the `alpha`, `chosen`, and `dsr` lines must remain identical.
3. **Real market data**: BTCUSDT daily spot klines from `2021-01` through `2023-12` (`HOLDOUT = 2023-01-01`, `COST = 10`, `TRAIN = 180`, `TEST = 30`, `ALPHAS = 0.001 0.01 0.1 1 10`). The monthly zip archives are **downloaded from Binance by the test** (`data.binance.vision`), verified against the SHA-256 checksums in `tests/binance.sha256`, and cached locally. **This data is not shipped with Crux and is subject to Binance's terms.**

## Common mistakes

- Selecting `chosen` by looking at holdout performance instead of development Sharpe.
- Using `i <= s` instead of `i + 1 <= s` for walk-forward training, which leaks the unknown label `y(s)` (known only at bar `s + 1`'s close).
- Forgetting to deduct trading costs `COST / 10000 * abs(w - previous)` during the holdout evaluation (or resetting `previous` between walk-forward blocks on development).
- Refitting the holdout model on holdout bars instead of training once on development bars and freezing it.
- Including development decision bars whose `date[t + 2] >= HOLDOUT`, leaking holdout prices into development returns.
- Reformatting `ALPHA` strings (for example printing `0.1` instead of `0.10`) or scaling the stage 8 features.
- Annualising `dev_sharpe` by `sqrt(252)` or reporting summed instead of compounded `test_return`.

## How real systems do it

The 2015 paper The Probability of Backtest Overfitting, by Bailey, Borwein, Lopez de Prado and Zhu, argues that a single hold-out is clearly inadequate for small samples, and it proposes swapping in-sample and out-of-sample data many times instead. Real research teams usually combine a time-ordered holdout that is opened only once, walk-forward validation and a deflated Sharpe correction. The single holdout here is one final check, so it cannot show how much the result depends on the choice of alpha. The trade-off is that a holdout is cheap and easy to explain but covers only one stretch of market history.

## Explain it back

In your own words: why must the development set stop at `date[t + 2] < HOLDOUT` rather than `date[t] < HOLDOUT`, and why does picking `ALPHA` by holdout return invalidate the out-of-sample test even if the ridge weights themselves were only trained on development bars? Why does the holdout result here not tell you whether the choice of alpha was lucky, and what would you add to answer that?
