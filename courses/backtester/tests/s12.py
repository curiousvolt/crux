"""Stage 12: tree-model. `predict TRAIN TEST` gates on 5-block CV accuracy > 0.55."""
import random

from crux_test import Fail

NUM_FEATURES = 4
N_TRAIN = 2000
N_TEST_SIGNAL = 1000
N_TEST_NOISE = 100
FLIP_PROB = 0.1
MIN_SIGNAL_ACC = 0.8
TIMEOUT = 15


def make_band_data(seed, n_rows):
    rng = random.Random(seed)
    xs = []
    ys = []
    for _ in range(n_rows):
        row = [rng.uniform(-1.0, 1.0) for _ in range(NUM_FEATURES)]
        y = 1 if abs(row[0]) < 0.5 else 0
        if rng.random() < FLIP_PROB:
            y = 1 - y
        xs.append(row)
        ys.append(y)
    return xs, ys


def make_coin_flip_data(seed, n_rows):
    rng = random.Random(seed)
    xs = []
    ys = []
    for _ in range(n_rows):
        row = [rng.uniform(-1.0, 1.0) for _ in range(NUM_FEATURES)]
        y = rng.randint(0, 1)
        xs.append(row)
        ys.append(y)
    return xs, ys


def format_train(xs, ys):
    header = ",".join([f"f{j + 1}" for j in range(NUM_FEATURES)] + ["y"])
    rows = [header]
    for row, y in zip(xs, ys):
        rows.append(",".join([f"{v:.6f}" for v in row] + [str(y)]))
    return "\n".join(rows) + "\n"


def format_test(xs):
    header = ",".join(f"f{j + 1}" for j in range(NUM_FEATURES))
    rows = [header]
    for row in xs:
        rows.append(",".join(f"{v:.6f}" for v in row))
    return "\n".join(rows) + "\n"


def cut_lines(lines, limit=12):
    text = "\n".join(lines[:limit])
    if len(lines) > limit:
        text += f"\n... ({len(lines)} lines in total)"
    return text if lines else "(nothing)"


def run_case(ctx, tag, label, train_xs, train_ys, test_xs):
    train_path = ctx.write(f"train_{tag}.csv", format_train(train_xs, train_ys).encode("utf-8"))
    test_path = ctx.write(f"test_{tag}.csv", format_test(test_xs).encode("utf-8"))
    ran = f"predict {train_path.name} {test_path.name}"
    res = ctx.run("predict", train_path, test_path, timeout=TIMEOUT, about=label)
    lines = res.lines()
    expected_len = 1 + len(test_xs)
    if len(lines) != expected_len:
        raise Fail(
            f"`{ran}` printed {len(lines)} lines for {label}, expected {expected_len} "
            f"(1 signal line + {len(test_xs)} prediction lines).",
            f"{expected_len} lines starting with `signal yes` or `signal no`",
            cut_lines(lines),
        )
    if lines[0] not in ("signal yes", "signal no"):
        raise Fail(
            f"`{ran}` printed invalid first line {lines[0]!r} for {label}.",
            "`signal yes` or `signal no`",
            lines[0],
        )
    preds = []
    for line_no, line in enumerate(lines[1:], 2):
        if line not in ("0", "1"):
            raise Fail(
                f"`{ran}` printed invalid prediction {line!r} on line {line_no} for {label}.",
                "`0` or `1`",
                cut_lines(lines),
            )
        preds.append(int(line))
    return ran, lines[0], preds


def run(ctx):
    signal_seeds = [ctx.rng.randrange(10**9) for _ in range(3)]
    noise_seeds = [ctx.rng.randrange(10**9) for _ in range(3)]

    for i, seed in enumerate(signal_seeds, 1):
        train_xs, train_ys = make_band_data(seed, N_TRAIN)
        test_xs, test_ys = make_band_data(seed + 10007, N_TEST_SIGNAL)
        label = f"planted non-linear signal (abs(f1) < 0.5, 10% flip, trial {i})"
        ran, signal_line, preds = run_case(ctx, f"sig_{i}", label, train_xs, train_ys, test_xs)
        if signal_line != "signal yes":
            raise Fail(
                f"`{ran}` printed `{signal_line}` for {label}, expected `signal yes` "
                "(a non-linear model should beat 0.55 out-of-block accuracy easily).",
                "signal yes",
                signal_line,
            )
        correct = sum(1 for p, y in zip(preds, test_ys) if p == y)
        acc = correct / len(test_ys)
        if acc < MIN_SIGNAL_ACC:
            raise Fail(
                f"`{ran}` achieved test accuracy {acc:.4f} for {label}, "
                f"expected at least {MIN_SIGNAL_ACC:.2f}.",
                f"accuracy >= {MIN_SIGNAL_ACC:.2f}",
                f"accuracy = {acc:.4f}",
            )

    for i, seed in enumerate(noise_seeds, 1):
        train_xs, train_ys = make_coin_flip_data(seed, N_TRAIN)
        test_xs, _ = make_coin_flip_data(seed + 20011, N_TEST_NOISE)
        label = f"independent coin-flip labels (pure noise, trial {i})"
        ran, signal_line, _ = run_case(ctx, f"noise_{i}", label, train_xs, train_ys, test_xs)
        if signal_line != "signal no":
            raise Fail(
                f"`{ran}` printed `{signal_line}` for {label}, expected `signal no`. "
                "Are you measuring accuracy on the training data instead of 5 held-out contiguous blocks?",
                "signal no",
                signal_line,
            )
