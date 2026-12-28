## What you are building

Before trusting a complex model on noisy market returns, you need a clean, well-regularised linear baseline. In this stage you implement **ridge regression with an unpenalised intercept** and cross-check your predictions directly against `scikit-learn`.

Before running the stage 11 test, install the test dependency:

```
pip install -r courses/backtester/requirements.txt
```

You may use `scikit-learn` or `NumPy` in your own code for this stage, or write the solver yourself using only the Python standard library.

## The idea

### Why regularise, and why leave the intercept alone

Plain ordinary least squares (OLS) chooses an intercept `b0` and feature weights `b = (b1, ..., bk)` to minimise squared error. On correlated or noisy financial features, OLS weights can swing wildly and overfit the training sample.

**Ridge regression** adds an L2 penalty proportional to `ALPHA >= 0` on the **feature weights only**:

```
minimise  sum((y_i - b0 - x_i . b)^2) + ALPHA * sum(b_j^2)
```

Leaving `b0` out of the penalty matters because the intercept captures the average level of `y`. Penalising `b0` shrinks every prediction toward zero even when the true baseline return or level is far from zero, and makes the fitted model depend on arbitrary shifts in your target units.

### The centering trick

Taking the derivative with respect to `b0` and setting it to zero gives the exact optimality condition:

```
b0 = y_mean - x_mean . b
```

Substituting `b0` back into the objective eliminates the intercept completely:

```
minimise  sum(((y_i - y_mean) - (x_i - x_mean) . b)^2) + ALPHA * sum(b_j^2)
```

Let `Xc` be the mean-centered training feature matrix (`x_i - x_mean`) and `yc` be the mean-centered target vector (`y_i - y_mean`). The optimal feature weights solve the `k x k` linear system:

```
(Xc^T Xc + ALPHA * I) b = Xc^T yc
```

Once you solve for `b` (for example with Gaussian elimination with partial pivoting, or Cholesky decomposition), recover `b0 = y_mean - x_mean . b`, and predict `b0 + x . b` on each test row. When `ALPHA = 0`, this reduces exactly to OLS.

## Your task

Implement the `ridge` command:

```
python main.py ridge TRAIN TEST ALPHA
```

- `TRAIN` is a CSV file with header `f1,...,fk,y` and at least one data row.
- `TEST` is a CSV file with header `f1,...,fk` (it may have zero data rows).
- `ALPHA` is a finite number `>= 0`.
- Fit ridge regression with an **unpenalised intercept** on `TRAIN`.
- Print one prediction per `TEST` row, ASCII, formatted to 6 decimal places (`:.6f`). Avoid printing `-0.000000`.
- If `TEST` has no data rows, print nothing and exit with code 0.

### Worked example

Suppose `ALPHA = 2` and `TRAIN` has `k = 1` feature and 3 rows:

```
f1,y
1,2
2,3
3,7
```

And `TEST` is:

```
f1
1
2
4
```

1. Compute means: `x_mean = (1 + 2 + 3) / 3 = 2`, `y_mean = (2 + 3 + 7) / 3 = 4`.
2. Center the data: `xc = [-1, 0, 1]`, `yc = [-2, -1, 3]`.
3. Form the normal equations:
   - `Xc^T Xc = (-1)^2 + 0^2 + 1^2 = 2`
   - `Xc^T yc = (-1)(-2) + (0)(-1) + (1)(3) = 5`
   - Add `ALPHA = 2` to the diagonal: `2 + 2 = 4`.
4. Solve for `b1`: `b1 = 5 / 4 = 1.25`.
5. Recover the unpenalised intercept: `b0 = 4 - 2 * 1.25 = 1.5`.
6. Predict on `TEST`:
   - `f1 = 1`: `1.5 + 1.25 * 1 = 2.750000`
   - `f1 = 2`: `1.5 + 1.25 * 2 = 4.000000`
   - `f1 = 4`: `1.5 + 1.25 * 4 = 6.500000`

Output:

```
2.750000
4.000000
6.500000
```

Notice what happens if you mistakenly penalise `b0`: the augmented system gives `b0 = 18/44` (`0.409091`) and `b1 = 73/44` (`1.659091`), predicting `3.727273` at `f1 = 2` instead of `4.000000`.

## How it is tested

The test compares your output against `sklearn.linear_model.Ridge(alpha=ALPHA, solver="cholesky")` with an absolute tolerance of `0.0001` on well-conditioned data. Test cases cover the worked example, an empty `TEST` CSV, `ALPHA = 0` (OLS equivalence), large `ALPHA = 100` with shifted features and a large intercept (`~100`), small `ALPHA = 0.01`, a 5-feature 100-row dataset, and seeded random datasets across varying feature counts, sample sizes, and penalties. If `scikit-learn` is not installed, the test reports a setup error telling you to run `pip install -r courses/backtester/requirements.txt`.

## Common mistakes

- Appending a column of `1`s to `X` and adding `ALPHA` to every diagonal entry of `X^T X`, which shrinks the intercept `b0` toward zero.
- Ignoring `ALPHA` and fitting unregularised ordinary least squares.
- Omitting the intercept term altogether (`b0 = 0`).
- Centering `X` and `y` during training and forgetting to add `y_mean - x_mean . b` (or subtract `x_mean` from test rows) at prediction time.
- Formatting predictions with fewer than 6 decimals or printing `-0.000000`.

## How real systems do it

scikit-learn's Ridge model minimises the squared error plus alpha times the squared size of the weights, and its fit_intercept option leaves the intercept unpenalised, the same choice this stage makes through centering. Solvers differ in speed and precision on large or badly scaled data, so production code rarely writes the normal equations by hand. The strength alpha is chosen on time-ordered validation data, never on a random split. The trade-off is stability and bias against the flexibility of an unpenalised fit.

## Explain it back

In your own words: why does centering `X` and `y` produce the exact same solution as adding an unpenalised intercept column, and why would penalising the intercept hurt a model when `y` has a large non-zero mean?
