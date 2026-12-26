"""Broken ridge: penalises the intercept along with the feature weights."""
import csv
import math
import sys


def _clean_zero(value):
    return 0.0 if abs(value) < 1e-12 else value


def load_train(path):
    with open(path, "r", encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader, None)
        if not header or len(header) < 2:
            raise ValueError("TRAIN CSV must have header f1,...,fk,y")
        feat_names = [col.strip() for col in header[:-1]]
        k = len(feat_names)
        xs = []
        ys = []
        for row in reader:
            if not row or all(not cell.strip() for cell in row):
                continue
            if len(row) != k + 1:
                raise ValueError(f"expected {k + 1} columns in TRAIN row, got {len(row)}")
            x = [float(cell) for cell in row[:k]]
            y = float(row[k])
            if not all(math.isfinite(v) for v in x) or not math.isfinite(y):
                raise ValueError("non-finite value in TRAIN CSV")
            xs.append(x)
            ys.append(y)
    if not xs:
        raise ValueError("TRAIN CSV contains no data rows")
    return feat_names, xs, ys


def load_test(path, expected_k):
    with open(path, "r", encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader, None)
        if not header or len(header) != expected_k:
            raise ValueError(f"TEST CSV header must have {expected_k} feature columns")
        xs = []
        for row in reader:
            if not row or all(not cell.strip() for cell in row):
                continue
            if len(row) != expected_k:
                raise ValueError(f"expected {expected_k} columns in TEST row, got {len(row)}")
            x = [float(cell) for cell in row]
            if not all(math.isfinite(v) for v in x):
                raise ValueError("non-finite value in TEST CSV")
            xs.append(x)
    return xs


def solve_linear(matrix, rhs):
    k = len(rhs)
    aug = [list(matrix[i]) + [rhs[i]] for i in range(k)]
    for col in range(k):
        pivot_row = max(range(col, k), key=lambda r: abs(aug[r][col]))
        pivot = aug[pivot_row][col]
        if abs(pivot) < 1e-15:
            raise ValueError("singular matrix in ridge regression")
        if pivot_row != col:
            aug[col], aug[pivot_row] = aug[pivot_row], aug[col]
        pivot_vals = aug[col]
        pivot = pivot_vals[col]
        for row in range(col + 1, k):
            factor = aug[row][col] / pivot
            if factor == 0.0:
                continue
            target = aug[row]
            for j in range(col, k + 1):
                target[j] -= factor * pivot_vals[j]
    sol = [0.0] * k
    for row in range(k - 1, -1, -1):
        total = aug[row][k]
        row_vals = aug[row]
        for j in range(row + 1, k):
            total -= row_vals[j] * sol[j]
        sol[row] = total / row_vals[row]
    return sol


def fit_ridge(xs, ys, alpha):
    # Bug: appends a column of 1s and adds alpha to the intercept diagonal too.
    k_aug = len(xs[0]) + 1
    ata = [[0.0] * k_aug for _ in range(k_aug)]
    aty = [0.0] * k_aug
    for row, y in zip(xs, ys):
        x_aug = [1.0] + row
        for i in range(k_aug):
            xi = x_aug[i]
            aty[i] += xi * y
            for j in range(i, k_aug):
                ata[i][j] += xi * x_aug[j]
    for i in range(k_aug):
        ata[i][i] += alpha
        for j in range(i + 1, k_aug):
            ata[j][i] = ata[i][j]
    weights = solve_linear(ata, aty)
    return weights[0], weights[1:]


def predict_ridge(intercept, coef, test_xs):
    return [intercept + sum(c * v for c, v in zip(coef, row)) for row in test_xs]


def run_ridge(args):
    if len(args) != 3:
        raise ValueError("usage: ridge TRAIN TEST ALPHA")
    alpha = float(args[2])
    if not math.isfinite(alpha) or alpha < 0.0:
        raise ValueError("ALPHA must be a finite number >= 0")
    feat_names, train_xs, train_ys = load_train(args[0])
    test_xs = load_test(args[1], len(feat_names))
    intercept, coef = fit_ridge(train_xs, train_ys, alpha)
    for pred in predict_ridge(intercept, coef, test_xs):
        sys.stdout.write(f"{_clean_zero(pred):.6f}\n")
