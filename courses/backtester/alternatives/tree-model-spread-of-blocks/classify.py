"""Stage 12: hand-written CART decision tree classifier, and our own gate between signal and luck."""
import csv
import math
import sys

MAX_DEPTH = 8
MIN_SAMPLES_LEAF = 15
NUM_BLOCKS = 5
BLOCKS = 20     # stretches of time, each much longer than the horizon
SURPRISE = 2.0  # standard errors above one half that we ask for


def load_train(path):
    """Return (k, xs, ys) from CSV with header f1,...,fk,y (y in {0, 1})."""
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
    """Return list of feature rows from CSV with header f1,...,fk."""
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


def _best_split(xs, ys, indices, ones, min_leaf):
    """Return (feature_index, threshold) minimizing weighted Gini, or None."""
    n = len(indices)
    parent_score = (ones * (n - ones)) / n
    best_score = parent_score - 1e-12
    best_feat = -1
    best_thresh = 0.0
    n_features = len(xs[0])
    step = max(min_leaf, n // 16)
    end_limit = n - min_leaf

    for feat in range(n_features):
        pairs = sorted((xs[i][feat], ys[i]) for i in indices)
        o_l = 0
        next_check = step
        for i in range(end_limit):
            v_cur, y_cur = pairs[i]
            o_l += y_cur
            n_l = i + 1
            v_next = pairs[i + 1][0]
            if n_l >= next_check and v_cur != v_next:
                n_r = n - n_l
                o_r = ones - o_l
                score = (o_l * (n_l - o_l)) / n_l + (o_r * (n_r - o_r)) / n_r
                if score < best_score:
                    best_score = score
                    best_feat = feat
                    best_thresh = 0.5 * (v_cur + v_next)
                next_check = n_l + step

    if best_feat < 0:
        return None
    return best_feat, best_thresh


def _build_tree(xs, ys, indices, depth, max_depth, min_leaf):
    n = len(indices)
    ones = sum(ys[i] for i in indices)
    if ones == 0 or ones == n or depth >= max_depth or n < 2 * min_leaf:
        return (1 if ones * 2 > n else 0,)

    split = _best_split(xs, ys, indices, ones, min_leaf)
    if split is None:
        return (1 if ones * 2 > n else 0,)

    feat, thresh = split
    left_idx = [i for i in indices if xs[i][feat] <= thresh]
    right_idx = [i for i in indices if xs[i][feat] > thresh]
    if not left_idx or not right_idx:
        return (1 if ones * 2 > n else 0,)

    left_node = _build_tree(xs, ys, left_idx, depth + 1, max_depth, min_leaf)
    right_node = _build_tree(xs, ys, right_idx, depth + 1, max_depth, min_leaf)
    return (feat, thresh, left_node, right_node)


def fit_tree(xs, ys, indices, max_depth=MAX_DEPTH, min_leaf=MIN_SAMPLES_LEAF):
    return _build_tree(xs, ys, indices, 0, max_depth, min_leaf)


def predict_one(node, row):
    while len(node) == 4:
        feat, thresh, left_node, right_node = node
        node = left_node if row[feat] <= thresh else right_node
    return node[0]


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
    """One 1 or 0 for each row: was it predicted right by a tree that never saw its block?"""
    n = len(xs)
    hits = []
    for val_start, val_end in contiguous_blocks(n):
        train_idx = [i for i in range(n) if i < val_start or i >= val_end]
        tree = fit_tree(xs, ys, train_idx)
        hits += ["1" if predict_one(tree, xs[i]) == ys[i] else "0" for i in range(val_start, val_end)]
    return "".join(hits)


def has_signal(hits, horizon):
    """Our decision. Rows that share bars stay in one block, so the spread between the blocks shows how much luck
    there is, whatever the horizon."""
    n = len(hits)
    cuts = [n * b // BLOCKS for b in range(BLOCKS + 1)]
    shares = [hits.count("1", a, b) / (b - a) - 0.5 for a, b in zip(cuts, cuts[1:])]
    mean = sum(shares) / BLOCKS
    spread = math.sqrt(sum((s - mean) ** 2 for s in shares) / (BLOCKS - 1))
    return mean > SURPRISE * spread / math.sqrt(BLOCKS)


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
    full_tree = fit_tree(train_xs, train_ys, list(range(len(train_xs))))
    for row in test_xs:
        sys.stdout.write(f"{predict_one(full_tree, row)}\n")
