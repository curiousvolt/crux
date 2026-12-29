"""Stage 10: purged, gapped rolling walk-forward splits, and our own plan for how much to train on and how often."""
import sys

from orders import load_full_bars

FIRST_TEST = 135  # the first bar we test
PART = 125        # the window holds one whole part of this many bars and grows through the next one
REFIT = 42        # train again after this many bars


def compute_splits(bars, horizon, train_size, test_size, gap):
    """Return list of (k, train_first, train_last, test_first, test_last) date tuples."""
    if horizon < 1:
        raise ValueError("H must be an integer >= 1")
    if train_size < 1:
        raise ValueError("TRAIN must be an integer >= 1")
    if test_size < 1:
        raise ValueError("TEST must be an integer >= 1")
    if gap < 0:
        raise ValueError("GAP must be an integer >= 0")

    n = len(bars)
    n_samples = n - horizon
    folds = []
    k = 0
    while True:
        s = train_size + k * test_size
        if s > n - 1 - horizon:
            break
        test_end = min(s + test_size, n_samples) - 1
        max_train = s - horizon - gap
        if max_train >= 0:
            train_start = max(0, max_train - train_size + 1)
            folds.append((k, bars[train_start][0], bars[max_train][0], bars[s][0], bars[test_end][0]))
        k += 1
    return folds


def run_splits(args):
    if len(args) != 5:
        raise ValueError("usage: splits BARS H TRAIN TEST GAP")
    horizon = int(args[1])
    train_size = int(args[2])
    test_size = int(args[3])
    gap = int(args[4])
    bars = load_full_bars(args[0])
    for k, train_first, train_last, test_first, test_last in compute_splits(
        bars, horizon, train_size, test_size, gap
    ):
        sys.stdout.write(f"{k} {train_first} {train_last} {test_first} {test_last}\n")


def plan_folds(n, horizon, gap):
    """Our decision. Return (train_first, train_last, test_first, test_last) as bar numbers."""
    folds = []
    last = n - 1 - horizon
    s = FIRST_TEST
    while s <= last:
        train_last = s - horizon - gap
        start = max(0, train_last // PART - 1) * PART  # drops a whole part at a time
        folds.append((start, train_last, s, min(s + REFIT - 1, last)))
        s += REFIT
    return folds


def run_plan(args):
    if len(args) != 3:
        raise ValueError("usage: plan BARS H GAP")
    bars = load_full_bars(args[0])
    for k, fold in enumerate(plan_folds(len(bars), int(args[1]), int(args[2]))):
        sys.stdout.write(f"{k} " + " ".join(bars[i][0] for i in fold) + "\n")
