"""Broken classifier: fits a linear model on raw features (cannot learn abs(f1) < 0.5)."""
import csv
import math
import sys

NUM_BLOCKS = 5
SURPRISE = 1.8


def load_train(path):
    with open(path, "r", encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader, None)
        if not header or len(header) < 2:
            raise ValueError("TRAIN CSV must have header f1,...,fk,y")
        k = len(header) - 1
        xs = []
        ys = []
        for row in reader:
            if not row or all(not cell.strip() for cell in row):
                continue
            if len(row) != k + 1:
                raise ValueError(f"expected {k + 1} columns in TRAIN row, got {len(row)}")
            x = [float(cell) for cell in row[:k]]
            if not all(math.isfinite(v) for v in x):
                raise ValueError("non-finite feature in TRAIN CSV")
            y_text = row[k].strip()
            if y_text not in ("0", "1"):
                raise ValueError(f"target y must be 0 or 1, got {y_text!r}")
            xs.append(x)
            ys.append(int(y_text))
    if len(xs) < NUM_BLOCKS:
        raise ValueError(f"TRAIN CSV must have at least {NUM_BLOCKS} rows")
    return k, xs, ys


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
                raise ValueError("non-finite feature in TEST CSV")
            xs.append(x)
    return xs


def _solve_linear(matrix, rhs):
    k = len(rhs)
    aug = [list(matrix[i]) + [rhs[i]] for i in range(k)]
    for col in range(k):
        pivot_row = max(range(col, k), key=lambda r: abs(aug[r][col]))
        if pivot_row != col:
            aug[col], aug[pivot_row] = aug[pivot_row], aug[col]
        pivot = aug[col][col]
        for row in range(col + 1, k):
            factor = aug[row][col] / pivot
            for j in range(col, k + 1):
                aug[row][j] -= factor * aug[col][j]
    sol = [0.0] * k
    for row in range(k - 1, -1, -1):
        total = aug[row][k] - sum(aug[row][j] * sol[j] for j in range(row + 1, k))
        sol[row] = total / aug[row][row]
    return sol


def fit_linear(xs, ys, indices):
    # Bug: linear model on raw features cannot capture abs(f1) < 0.5.
    n = len(indices)
    k = len(xs[0])
    x_mean = [sum(xs[i][j] for i in indices) / n for j in range(k)]
    y_mean = sum(ys[i] for i in indices) / n
    ata = [[0.0] * k for _ in range(k)]
    aty = [0.0] * k
    for idx in indices:
        yc = ys[idx] - y_mean
        xc = [xs[idx][j] - x_mean[j] for j in range(k)]
        for i in range(k):
            aty[i] += xc[i] * yc
            for j in range(i, k):
                ata[i][j] += xc[i] * xc[j]
    for i in range(k):
        ata[i][i] += 1.0
        for j in range(i + 1, k):
            ata[j][i] = ata[i][j]
    coef = _solve_linear(ata, aty)
    intercept = y_mean - sum(x_mean[j] * coef[j] for j in range(k))
    return intercept, coef


def predict_one(model, row):
    intercept, coef = model
    return 1 if intercept + sum(c * v for c, v in zip(coef, row)) >= 0.5 else 0


def contiguous_blocks(n, num_blocks=NUM_BLOCKS):
    base, rem = divmod(n, num_blocks)
    blocks = []
    start = 0
    for b in range(num_blocks):
        end = start + base + (1 if b < rem else 0)
        blocks.append((start, end))
        start = end
    return blocks


def held_out_hits(xs, ys):
    """One 1 or 0 for each row: was it predicted right by a model that never saw its block?"""
    n = len(xs)
    hits = []
    for val_start, val_end in contiguous_blocks(n):
        train_idx = [i for i in range(n) if i < val_start or i >= val_end]
        model = fit_linear(xs, ys, train_idx)
        hits += ["1" if predict_one(model, xs[i]) == ys[i] else "0" for i in range(val_start, val_end)]
    return "".join(hits)


def has_signal(hits, horizon):
    """Our decision. Labels that look `horizon` bars ahead share bars, so count only one row in `horizon` as news."""
    separate = len(hits) / horizon
    luck = 0.5 / math.sqrt(separate)  # standard deviation of the share of hits, for a coin
    return hits.count("1") / len(hits) - 0.5 > SURPRISE * luck


def run_gate(args):
    if len(args) != 1:
        raise ValueError("usage: gate HITS")
    with open(args[0], "r", encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                horizon, hits = line.split()
                sys.stdout.write("yes\n" if has_signal(hits, int(horizon)) else "no\n")


def run_predict(args):
    if len(args) != 2:
        raise ValueError("usage: predict TRAIN TEST")
    k, train_xs, train_ys = load_train(args[0])
    test_xs = load_test(args[1], k)
    hits = held_out_hits(train_xs, train_ys)
    signal = "yes" if has_signal(hits, 1) else "no"
    sys.stdout.write(f"signal {signal}\nhits {hits}\n")
    model = fit_linear(train_xs, train_ys, list(range(len(train_xs))))
    for row in test_xs:
        sys.stdout.write(f"{predict_one(model, row)}\n")
