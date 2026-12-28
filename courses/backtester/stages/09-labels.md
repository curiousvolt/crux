## What you are building

Features describe what you know at the close of bar `t`; **labels** describe what happened afterward so a model has a target to predict. Just like orders in stage 3, a label must reflect a trade you could actually execute. In this stage you build forward-return and binary-direction labels that enter at the **next bar's open** `o[t + 1]` and exit at the close `c[t + H]`.

## The idea

### Matching labels to real fills

If a strategy computes its features at the close of bar `t`, it cannot magically fill at `c[t]`, by the time you know `c[t]`, the closing bell has already rung. The earliest honest entry price is the **next bar's open**, `o[t + 1]`.

Over an `H`-bar horizon (`H >= 1`), the trade exits at the close of bar `t + H`, price `c[t + H]`:

- **Forward return**: `ret = c[t + H] / o[t + 1] - 1`.
- **Direction label**: `up = 1` if `ret > 0`, else `0`.

Look at the special case `H = 1`: you decide at the close of bar `t`, buy at the open of bar `t + 1`, and exit at the close of bar `t + 1` (the intraday return of bar `t + 1`). Overnight gaps between `c[t]` and `o[t + 1]` are **not** captured in your return because you could not buy before the gap.

### Only fully observed labels count

A bar `t` has a label only when bar `t + H` exists in `BARS`, meaning `t + H <= n - 1` (where `n` is the number of bars, indexed `0 .. n - 1`). Notice the last `H` bars have no label because their outcome lies past the end of the file. If `n <= H`, print nothing.

Horizons count **bars**, never calendar days. Across a weekend or market holiday, bar `t + 2` is simply two rows later in `BARS`.

As in stage 8, you may use the Python standard library, NumPy, or pandas, as long as each label aligns the decision date `t` with `o[t + 1]` and `c[t + H]` cleanly.

## Your task

Implement the `labels` command:

```
python main.py labels BARS H
```

- `BARS` is a clean stage 1 CSV (`date,open,high,low,close,volume`) sorted by `date` ascending.
- `H` is an integer `>= 1`.
- For every `t` with `t + H <= len(bars) - 1`, print one ASCII line with single spaces:

```
date exit_date ret up
```

where:

- `date` is the date of bar `t` (decision bar),
- `exit_date` is the date of bar `t + H` (exit bar),
- `ret` is `c[t + H] / o[t + 1] - 1`, formatted to 6 decimal places,
- `up` is `1` if `ret > 0`, else `0` (so an exact `0.000000` return gets `up = 0`).

If `len(bars) <= H`, print nothing and exit with code 0.

### Worked example

`H = 2`, `BARS` has 5 bars (with a weekend gap between `2024-01-05` and `2024-01-08`):

```
date,open,high,low,close,volume
2024-01-02,100.00,103.00,99.00,101.00,1000
2024-01-03,100.00,106.00,99.00,104.00,1000
2024-01-04,105.00,108.00,104.00,105.00,1000
2024-01-05,104.00,107.00,100.00,105.00,1000
2024-01-08,106.00,106.00,98.00,98.80,1000
```

Here `n = 5` and `H = 2`, so labelled bars are `t = 0, 1, 2` (`t + 2 <= 4`):

1. **`t = 0` (`2024-01-02`)**: enter at `o[1] = 100.00`, exit at `c[2] = 105.00` (`2024-01-04`).
   - `ret = 105.00 / 100.00 - 1 = 0.050000`. Since `ret > 0`, `up = 1`.
2. **`t = 1` (`2024-01-03`)**: enter at `o[2] = 105.00`, exit at `c[3] = 105.00` (`2024-01-05`).
   - `ret = 105.00 / 105.00 - 1 = 0.000000`. Since `ret` is not strictly positive, `up = 0`.
3. **`t = 2` (`2024-01-04`)**: enter at `o[3] = 104.00`, exit at `c[4] = 98.80` (`2024-01-08`).
   - `ret = 98.80 / 104.00 - 1 = -0.050000`. Since `ret <= 0`, `up = 0`.
4. Bars `t = 3` and `t = 4` have `t + 2 > 4`, so they emit nothing.

Output:

```
2024-01-02 2024-01-04 0.050000 1
2024-01-03 2024-01-05 0.000000 0
2024-01-04 2024-01-08 -0.050000 0
```

## How it is tested

The test checks exact dates, exact `up` values (`0` or `1`), exact 6-decimal formatting, and allows an absolute error of `0.000002` on `ret`. Scenarios include the worked example, an empty CSV, `n == H` and `n < H` (printing nothing), the minimum `n == H + 1` input (printing 1 line), `H = 1` with large overnight gaps between `c[t]` and `o[t + 1]`, an `H = 3` dataset where every return is exactly `0.000000` (all `up = 0`), and 50 random bars tested with `H = 1, 3, 5, 10`.

## Common mistakes

- Using `c[t]` (the decision bar's close) as the entry price instead of `o[t + 1]` (the next bar's open), crediting the strategy with overnight gaps it could not trade.
- Exiting at `c[t + H - 1]` instead of `c[t + H]`, an off-by-one mistake that treats `H` as inclusive of bar `t`.
- Setting `up = 1 if ret >= 0 else 0`, which mislabels flat (`0.000000`) returns as `1`.
- Printing `exit_date` as `date + timedelta(days=H)` instead of taking the date of bar `t + H` (breaking across weekends and holidays).
- Printing `date` as bar `t + 1` instead of the decision bar `t`.

## How real systems do it

Labels that use future prices are the targets a supervised model learns, so a training row's label window must not overlap the test period. Researchers choose between fixed-horizon returns, as in this stage, and event-based labels such as the triple-barrier method described by Marcos Lopez de Prado in Advances in Financial Machine Learning. Fixed horizons are simple to audit, but they treat a quiet day and a crash day the same way. The trade-off is simplicity against how closely the label matches what a trader would actually do.

## Explain it back

In your own words: why does entering a label at `c[t]` instead of `o[t + 1]` produce a backtest illusion, and why does a horizon `H = 1` label still have a non-zero return even though it enters and exits on bar `t + 1`?
