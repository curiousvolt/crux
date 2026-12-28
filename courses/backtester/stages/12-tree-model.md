## What you are building

A linear model cannot capture non-linear regions like "price goes up only when an indicator sits in a quiet middle range instead of an extreme tail." In this stage you build a **non-linear binary classifier** (such as a decision tree) paired with an honest **5-block contiguous out-of-block signal gate** that refuses to claim signal on pure coin-flip noise.

You may use the Python standard library, NumPy, or `scikit-learn` in your own code. The reference solution is a small CART decision tree written from scratch using only the standard library.

## The idea

### Why trees capture non-linear regions linear models miss

Consider four features `f1, f2, f3, f4` drawn uniformly from `[-1, 1]`, with binary label `y = 1` if `abs(f1) < 0.5` else `0` (flipped 10 percent of the time as noise). Because the label band is symmetric around `0`, every single feature has zero correlation with `y` on its own, so a linear model on raw features scores around `0.50`.

A **decision tree** splits the space recursively using axis-aligned threshold rules (`feature <= threshold`):

- A **depth-1 stump** can isolate one side of the band (for example, `f1 <= -0.5`). With 10 percent label flips, the pure-`0` left quarter (`f1 <= -0.5`) has `0.25 * 0.9 = 0.225` accuracy contribution; the right three-quarters contain `0.50` unflipped `1`s and `0.25` unflipped `0`s, so `0.50 * 0.9 + 0.25 * 0.1 = 0.475` of all rows there are `1`. Predicting `0` on the left and `1` on the right scores about `0.70` overall, and Gini impurity drops from `0.50` at the root to `59/150` (about `0.393`), so a greedy split finds the boundary reliably.
- A **two-level tree** splits the remaining branch at `f1 <= 0.5`, separating the middle band `-0.5 < f1 < 0.5` from both outer tails and scoring around `0.90` (matching the 10 percent flip floor).

### Gini impurity

For a node with `n` rows containing `ones` rows with `y = 1`, the probability of class 1 is `p = ones / n` and the **Gini impurity** is:

```
G = 1 - p^2 - (1 - p)^2 = 2 * p * (1 - p)
```

A pure node (`p = 0` or `p = 1`) has `G = 0`; a 50/50 node has `G = 0.5`. To choose a split dividing the node into left (`n_l`, `o_l`) and right (`n_r`, `o_r`), pick the `(feature, threshold)` that minimises the weighted child impurity:

```
(n_l / n) * G_l + (n_r / n) * G_r
```

Equivalently (dropping the constant factor `2 / n`), minimise:

```
o_l * (n_l - o_l) / n_l  +  o_r * (n_r - o_r) / n_r
```

### Guarding against overfitting with a 5-block gate

A deep tree can memorize pure random noise and look great on the data it was trained on. To test whether a dataset actually contains learnable signal:

1. Split the `TRAIN` rows (in their given time order, without shuffling) into **5 contiguous blocks**.
2. For each block, fit a fresh model on the **other 4 blocks** and predict the held-out block.
3. Compute the overall out-of-block accuracy: `total_correct / len(TRAIN)`.
4. Print `signal yes` iff overall accuracy is strictly greater than `0.55`; otherwise print `signal no`.
5. Finally, fit a fresh model on **all** `TRAIN` rows and predict `0` or `1` for every `TEST` row.

On pure coin flips, out-of-block predictions are still independent coin flips regardless of how deep the tree is, so on 2000 rows the accuracy stays tightly around `0.50` (standard deviation `0.011`), far below `0.55`.

### Making a hand-written tree fast and reliable

To keep a pure-Python tree fast and avoid peeling off tiny 1 percent noise slivers at the tails:

- Sort `(feature_value, y)` once per feature at each node and scan in a single linear pass.
- Require `min_samples_leaf` rows on each side (for example `15`) and cap `max_depth` (for example `8`).
- Evaluate candidate thresholds at roughly 16 evenly spaced quantile steps (`step = max(min_leaf, n // 16)`), only when adjacent feature values differ (`v_cur != v_next`).

## Your task

Implement the `predict` command:

```
python main.py predict TRAIN TEST
```

- `TRAIN` is a CSV file with header `f1,...,fk,y`, where `y` is `0` or `1`, rows in time order.
- `TEST` is a CSV file with header `f1,...,fk`.
- Print `signal yes` or `signal no` on the first line (`yes` iff 5-block contiguous out-of-block accuracy `> 0.55`).
- Then print one line `0` or `1` per `TEST` row from a model fitted on **all** `TRAIN` rows.
- Output must be ASCII with no extra text.

### Worked example

Suppose `TRAIN` has 10 rows obeying `y = 1` if `abs(f1) < 0.5` else `0` (5 contiguous blocks of 2 rows each, with `f2` as an uninformative distractor):

| Row | Block | `f1` | `f2` | `y` |
|---|---|---|---|---|
| 0 | 0 | -0.9 | -0.8 | 0 |
| 1 | 0 | -0.3 | -0.6 | 1 |
| 2 | 1 | 0.8 | -0.4 | 0 |
| 3 | 1 | 0.1 | -0.2 | 1 |
| 4 | 2 | -0.6 | 0.0 | 0 |
| 5 | 2 | 0.0 | 0.2 | 1 |
| 6 | 3 | 0.7 | 0.4 | 0 |
| 7 | 3 | 0.3 | 0.6 | 1 |
| 8 | 4 | -0.8 | 0.8 | 0 |
| 9 | 4 | -0.1 | 0.9 | 1 |

To keep this tiny example easy to trace by hand, we skip `min_samples_leaf` and quantile spacing here and evaluate every adjacent distinct threshold using the unscaled score `S = o_l * (n_l - o_l) / n_l + o_r * (n_r - o_r) / n_r` (weighted Gini equals `(2 / n) * S`).

At the root, `5` of `10` rows are `1`, so `G = 1 - 0.5^2 - 0.5^2 = 0.50` (`S = 2.5`).

- On `f1` sorted ascending: `(-0.9,0), (-0.8,0), (-0.6,0), (-0.3,1), (-0.1,1), (0.0,1), (0.1,1), (0.3,1), (0.7,0), (0.8,0)`. Splitting at `f1 <= -0.45` (midpoint of `-0.6` and `-0.3`) gives a pure left child (`3` zeros, `G_l = 0`) and a right child with `5` ones and `2` zeros (`S = 0 + 5 * 2 / 7 = 10/7`, about `1.429`; weighted Gini `2/7`, about `0.286`). The right-tail split at `f1 <= 0.50` gives `S = 5 * 3 / 8 + 0 = 15/8 = 1.875` (weighted Gini `0.375`), and every other `f1` split is worse.
- On `f2`, labels alternate `0,1,0,1,0,1,0,1,0,1`, so the best split (peeling off one end) gives `S = 5 * 4 / 9 = 20/9` (about `2.222`).

So the root chooses `f1 <= -0.45`:

- Left child (`-0.9, -0.8, -0.6`): pure `0` (`G_l = 0`) -> predicts `0`.
- Right child (`-0.3, -0.1, 0.0, 0.1, 0.3, 0.7, 0.8`): splitting at `f1 <= 0.50` (midpoint of `0.3` and `0.7`) gives `5` ones (`G = 0`, predicts `1`) and `2` zeros (`G = 0`, predicts `0`), for weighted Gini `0`. No `f2` split can separate the zeros at `-0.4` and `0.4` from the surrounding ones.

Now run the 5-block gate, fitting the exact greedy Gini tree on the other 8 rows each time. Because every block removes one `0` and one `1`, `f2` stays strictly alternating `0,1,0,1,0,1,0,1` in every fold (best `f2` root score `S = 4 * 3 / 7 = 12/7`, about `1.714`), and never separates the second-level child purely:

- Block 0 (rows 0, 1 held out; train has `2` left zeros, `4` middle ones, `2` right zeros): `f1 <= -0.35` and `f1 <= 0.50` both score `S = 4 * 2 / 6 = 4/3` (about `1.333`, beating `f2`). Scanning left to right picks `f1 <= -0.35` at the root and `f1 <= 0.50` in the right child. Row 0 (`-0.9 <= -0.35`) -> `0` (correct). Row 1 (`-0.35 < -0.3 <= 0.50`) -> `1` (correct).
- Block 1 (rows 2, 3 held out; train has `3` left zeros, `4` middle ones, `1` right zero): `f1 <= -0.45` uniquely wins at the root (`S = 4 * 1 / 5 = 0.800` vs `12/7` at `0.50`), and the right child splits at `f1 <= 0.50`. Row 2 (`0.8 > 0.50`) -> `0` (correct). Row 3 (`-0.45 < 0.1 <= 0.50`) -> `1` (correct).
- Block 2 (rows 4, 5 held out; train has `2` left zeros, `4` middle ones, `2` right zeros): root picks `f1 <= -0.55` (`S = 4/3`, tying `0.50`), and the right child splits at `f1 <= 0.50`. Row 4 (`-0.6 <= -0.55`) -> `0` (correct). Row 5 (`-0.55 < 0.0 <= 0.50`) -> `1` (correct).
- Block 3 (rows 6, 7 held out; train has `3` left zeros, `4` middle ones, `1` right zero): root picks `f1 <= -0.45` (`S = 0.800`), and the right child splits at `f1 <= 0.45` (midpoint of `0.1` and `0.8`). Row 6 (`0.7 > 0.45`) -> `0` (correct). Row 7 (`-0.45 < 0.3 <= 0.45`) -> `1` (correct).
- Block 4 (rows 8, 9 held out; train has `2` left zeros, `4` middle ones, `2` right zeros): root picks `f1 <= -0.45` (`S = 4/3`, tying `0.50`), and the right child splits at `f1 <= 0.50`. Row 8 (`-0.8 <= -0.45`) -> `0` (correct). Row 9 (`-0.45 < -0.1 <= 0.50`) -> `1` (correct).

This hand trace is an idealised tree with no minimum leaf size. If you run the shipped program (minimum 15 rows per leaf) on this 10-row table, it cannot split 8 training rows at all. It prints `signal no` and predicts `0` for every test row. The real tests use 2000 training rows, where the minimum leaf size does not stop the tree from finding the `abs(f1) < 0.5` band. The hand trace shows the idea: the splits that find the band are the ones that score best.

## How it is tested

The test runs two suites using multiple seeds derived from `ctx.rng`:

1. **Planted non-linear signal (3 trials):** 4 features uniform in `[-1, 1]`, `y = 1` if `abs(f1) < 0.5` else `0`, with each label flipped independently with probability `0.1`. `TRAIN` has 2000 rows and `TEST` has 1000 rows. Your program must print `signal yes` and reach test accuracy `>= 0.80` against the flipped test labels.
2. **Pure coin-flip noise (3 trials):** 4 features uniform in `[-1, 1]`, `y` independent fair coin flips (`0` or `1`). `TRAIN` has 2000 rows and `TEST` has 100 rows. Your program must print `signal no`.

Each run must finish well inside the timeout (15 seconds per call).

## Common mistakes

- Using a linear model or a depth-1 decision stump, which cannot represent both boundaries of `abs(f1) < 0.5` (scoring about `0.50` and `0.70`, below the `0.80` requirement).
- Measuring the `signal yes/no` accuracy on the training data (in-sample) instead of on the 5 held-out contiguous blocks, which turns pure coin flips into `signal yes`.
- Checking `accuracy >= 0.55` instead of strictly `> 0.55`.
- Evaluating splits where `v_cur == v_next`, which creates impossible partitions and corrupts impurity counts.
- Returning predictions from only one CV block's model instead of fitting a fresh model on all `TRAIN` rows for `TEST`.
- Testing every threshold with `min_samples_leaf = 1` on a noisy root, peeling off tiny tail slivers until `max_depth` runs out.

## How real systems do it

Production teams usually fit ensembles such as random forests or gradient boosting, which combine many trees, instead of one tree. scikit-learn's DecisionTreeClassifier uses Gini impurity by default, the same measure this stage uses. Depth and minimum leaf size are the main controls against overfitting, and they should be tuned on validation blocks rather than on the test data. A single tree is easy to read but unstable, because a small change in the data can change the root split. The trade-off is interpretability against accuracy and stability.

## Explain it back

In your own words: why does a 5-block out-of-block accuracy gate catch overfitting on coin-flip labels even when the model is deep enough to memorize the training set, and why do a linear model and a depth-1 decision stump fall short on `abs(f1) < 0.5` (scoring around `0.50` and `0.70`) even though `f1` contains a strong signal?
