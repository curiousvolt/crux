## What you are building

Even with causal features (stage 8) and realistic labels (stage 9), random k-fold cross-validation still lies on financial time series. Worse, even a naive chronological split leaks if a training sample's **forward label** finishes after the test period begins. In this stage you build a **purged, gapped rolling walk-forward splitter** that guarantees every training sample's label is completely known before the first test bar closes.

## The idea

### Why simple time splits still leak

Suppose you train on bars `0 .. 9` and test on bars `10 .. 14`, with label horizon `H = 3`. Sample `i = 9` has its label decided by `c[9 + 3] = c[12]`, which lies **inside** the test window! Even sample `i = 8` uses `c[11]`. Training on those overlapping labels lets the model indirectly memorize prices from the future test fold.

Removing every training sample whose label overlaps the test period is called **purging**. Adding an optional extra safety buffer of `GAP` bars after the purge further reduces serial correlation between the end of training and the start of testing.

### Exact fold geometry

Let `n` be the number of bars in `BARS`, indexed `0 .. n - 1`. With horizon `H >= 1`:

- The **labelled samples** are indices `t = 0 .. n - 1 - H` (so there are `n - H` labelled samples in total).
- Fold `k` (`k = 0, 1, 2, ...`) starts testing at:
  ```
  s = TRAIN + k * TEST
  ```
  Continue for as long as `s <= n - 1 - H`.
- The **test samples** for fold `k` are `s .. min(s + TEST, n - H) - 1` (inclusive). The last fold may be shorter than `TEST` if fewer samples remain.
- A labelled sample `i >= 0` is **eligible to train fold `k`** only if:
  ```
  i + H + GAP <= s
  ```
  Because sample `i`'s exit close is `c[i + H]`, this guarantees its label is already known, with `GAP` spare bars, at the close of the first test bar `s`.
- Equivalently, the highest eligible training index is `max_train = s - H - GAP`.
  - If `max_train < 0`, no training sample is eligible: **skip fold `k`**, but keep the fold numbering (`k` still increments for the next fold).
  - Otherwise, **training** uses the **last `TRAIN`** eligible samples (`max(0, max_train - TRAIN + 1) .. max_train`), or all eligible samples if fewer than `TRAIN` exist.

Notice the training window is **rolling** (capped at `TRAIN` samples), not expanding from bar `0` forever.

## Your task

Implement the `splits` command:

```
python main.py splits BARS H TRAIN TEST GAP
```

- `BARS` is a clean stage 1 CSV (`date,open,high,low,close,volume`) sorted by `date` ascending.
- `H`, `TRAIN`, `TEST` are integers `>= 1`; `GAP` is an integer `>= 0`.
- For each non-skipped fold `k`, print one ASCII line with single spaces:

```
k train_first train_last test_first test_last
```

where the last four fields are the **bar dates** (decision dates, not exit dates) of the first and last training samples and the first and last test samples.

If no fold has both a test sample and at least one eligible training sample, print nothing and exit with code 0.

You may use the Python standard library, NumPy, or pandas, as long as the exact index bounds match the rules above and no future information leaks into training.

### Worked example

Parameters: `H = 3`, `TRAIN = 3`, `TEST = 2`, `GAP = 1`.

`BARS` has `n = 13` consecutive daily bars:

```
index  0 : 2024-01-01    index  7 : 2024-01-08
index  1 : 2024-01-02    index  8 : 2024-01-09
index  2 : 2024-01-03    index  9 : 2024-01-10
index  3 : 2024-01-04    index 10 : 2024-01-11  (unlabelled)
index  4 : 2024-01-05    index 11 : 2024-01-12  (unlabelled)
index  5 : 2024-01-06    index 12 : 2024-01-13  (unlabelled)
index  6 : 2024-01-07
```

Here `n - H = 10`, so labelled samples are `0 .. 9` (the last valid sample index is `n - 1 - H = 9`). Eligibility is `i + 3 + 1 <= s`, so `max_train = s - 4`:

1. **`k = 0`**: `s = 3 + 0 * 2 = 3`. `max_train = 3 - 4 = -1 < 0` -> no eligible training sample. **Skip fold `0`**, but still advance `k` to `1`.
2. **`k = 1`**: `s = 3 + 1 * 2 = 5`.
   - Test: `5 .. min(7, 10) - 1 = 5 .. 6` (`2024-01-06` to `2024-01-07`).
   - Eligible: `0 .. 1` (`max_train = 5 - 4 = 1`). Only 2 eligible samples (`< TRAIN = 3`), so keep all: `0 .. 1` (`2024-01-01` to `2024-01-02`).
3. **`k = 2`**: `s = 3 + 2 * 2 = 7`.
   - Test: `7 .. min(9, 10) - 1 = 7 .. 8` (`2024-01-08` to `2024-01-09`).
   - Eligible: `0 .. 3` (4 samples). Take the last `TRAIN = 3`: `1 .. 3` (`2024-01-02` to `2024-01-04`).
4. **`k = 3`**: `s = 3 + 3 * 2 = 9`.
   - Test: `9 .. min(11, 10) - 1 = 9 .. 9` (`2024-01-10` to `2024-01-10`, partial final fold).
   - Eligible: `0 .. 5`. Take the last `TRAIN = 3`: `3 .. 5` (`2024-01-04` to `2024-01-06`).
5. **`k = 4`**: `s = 3 + 4 * 2 = 11 > 9`. Stop.

Output:

```
1 2024-01-01 2024-01-02 2024-01-06 2024-01-07
2 2024-01-02 2024-01-04 2024-01-08 2024-01-09
3 2024-01-04 2024-01-06 2024-01-10 2024-01-10
```

## How it is tested

The test checks exact fold numbers and exact dates for every line. Scenarios include the worked example (skipped `k = 0`, partial training window, rolling window dropping bar `0`, partial final test fold), empty and too-short inputs (`n <= H`, `n - H <= TRAIN`, and a case where every fold is skipped), `GAP = 0` with `H = 2` and `H = 1`, multiple skipped leading folds (starting at `k = 3`) with weekend gaps, exact-multiple and partial-last folds over 40 trading bars, large `GAP = 10`, and seeded random combinations of `(n, H, TRAIN, TEST, GAP)`.

## Common mistakes

- Checking `i + GAP <= s` and forgetting `H`, allowing training labels whose exit bar `i + H` falls inside the test window.
- Checking `i + H <= s` and ignoring `GAP`.
- Using an expanding training window starting at index `0` instead of keeping only the last `TRAIN` eligible samples.
- Renumbering printed folds starting at `0` after skipping an empty leading fold instead of preserving fold index `k`.
- Using `< s` instead of `<= s` in the eligibility inequality `i + H + GAP <= s`.
- Letting the test window extend past the last labelled sample `n - 1 - H` into the final `H` unlabelled bars.
- Using calendar days instead of bar indices when computing `s`, `max_train`, or `test_end`.

## How real systems do it

scikit-learn's TimeSeriesSplit has a gap parameter that excludes samples between the end of the training set and the test set, which is the same idea as GAP here. Its training set grows with each fold by default, which is an expanding window, and max_train_size can cap it to a rolling window. The purging and embargo rules in Lopez de Prado's book go further, removing training samples whose labels overlap the test period, which a plain gap does not do when labels look several bars ahead. The trade-off is data volume against how quickly the model adapts when the market changes.

## Explain it back

In your own words: why does setting `GAP = 0` still prevent direct label overlap when `i + H <= s` is enforced, and what extra problem does a positive `GAP` guard against in real financial time series?
