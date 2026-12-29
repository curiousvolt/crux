"""Stage 12: tree-model. `predict TRAIN TEST` classifies, and `gate HITS` says whether a result can be more than luck.

The decision is the gate. Two costs pull against each other: noise that it lets through, and real signals that it
throws away. The test invents thousands of ideas of both kinds and counts. In one load each row stands alone; in the
other the labels overlap, so that one lucky stretch makes many hits."""
import math
import random

from crux_test import Fail

NUM_FEATURES = 4
N_TRAIN = 2000
N_TEST_SIGNAL = 1000
N_TEST_NOISE = 100
FLIP_PROB = 0.1
MIN_SIGNAL_ACC = 0.8
TIMEOUT = 15

IDEAS = 2000        # invented ideas of each kind, for each load
SLOW = 10           # the invented predictions change slowly: each looks back this many bars
LOADS = [(250, 1, 0.31, 0.6217), (2500, 5, 0.115, None)]  # rows, horizon, lean, and how often a signal is right
NOISE_LIMIT = 50    # decision: ideas out of 1,000 without any signal that may pass
MISSED_LIMIT = 100  # decision: ideas out of 1,000 with a real signal that may be thrown away
GATE_TIMEOUT = 60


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
    """Run `predict` and return its signal line, its hits and its predictions."""
    train_path = ctx.write(f"train_{tag}.csv", format_train(train_xs, train_ys).encode("utf-8"))
    test_path = ctx.write(f"test_{tag}.csv", format_test(test_xs).encode("utf-8"))
    ran = f"predict {train_path.name} {test_path.name}"
    res = ctx.run("predict", train_path, test_path, timeout=TIMEOUT, about=label)
    lines = res.lines()
    expected_len = 2 + len(test_xs)
    if len(lines) != expected_len:
        raise Fail(
            f"`{ran}` printed {len(lines)} lines for {label}, expected {expected_len} "
            f"(the signal line, the hits line and {len(test_xs)} predictions).",
            f"{expected_len} lines starting with `signal yes` or `signal no`",
            cut_lines([line[:80] for line in lines]),
        )
    if lines[0] not in ("signal yes", "signal no"):
        raise Fail(
            f"`{ran}` printed invalid first line {lines[0][:80]!r} for {label}.",
            "`signal yes` or `signal no`",
            lines[0][:80],
        )
    key, _, hits = lines[1].partition(" ")
    if key != "hits" or len(hits) != len(train_xs) or hits.strip("01"):
        raise Fail(
            f"`{ran}` printed an invalid second line for {label}. It must hold one 0 or 1 for each of the "
            f"{len(train_xs)} rows of TRAIN, in the order of the rows.",
            f"`hits ` and {len(train_xs)} digits",
            lines[1][:80],
        )
    preds = []
    for line_no, line in enumerate(lines[2:], 3):
        if line not in ("0", "1"):
            raise Fail(
                f"`{ran}` printed invalid prediction {line!r} on line {line_no} for {label}.",
                "`0` or `1`",
                cut_lines([line[:80] for line in lines]),
            )
        preds.append(int(line))
    answer = run_gate(ctx, f"hits_{tag}.txt", [(1, hits)], label)[0]
    if lines[0] != f"signal {'yes' if answer else 'no'}":
        raise Fail(
            f"`{ran}` printed `{lines[0]}` for {label}, but `gate` answers `{'yes' if answer else 'no'}` for the hits "
            "that it printed. Both must use the same rule.",
            f"signal {'yes' if answer else 'no'}",
            lines[0],
        )
    return ran, lines[0], hits, preds


def run_gate(ctx, name, ideas, about):
    """Run `gate` on a list of (H, hits) and return True for each `yes`."""
    path = ctx.write(name, "".join(f"{h} {hits}\n" for h, hits in ideas).encode("ascii"))
    lines = ctx.run("gate", path, timeout=GATE_TIMEOUT, about=about).lines()
    if len(lines) != len(ideas) or any(line not in ("yes", "no") for line in lines):
        raise Fail(f"`gate {name}` must print one line for each of the {len(ideas)} lines in the file, `yes` or `no`. The "
                   f"input was {about}.", f"{len(ideas)} lines, each `yes` or `no`", cut_lines([x[:80] for x in lines]))
    return [line == "yes" for line in lines]


def ideas_hits(np, rng, count, rows, horizon, lean):
    """Hits of `count` invented ideas, as strings of 0 and 1. The price is a random walk. The prediction is the sign of
    a slow series that has nothing to do with the price, and the label is the sign of the next `horizon` returns. With
    a `lean`, each return leans towards the prediction made before it, by that many standard deviations."""
    noise = rng.standard_normal((count, rows + horizon + SLOW), dtype="f4").cumsum(axis=1)
    guess = np.where(noise[:, SLOW:] > noise[:, :-SLOW], 1, -1)
    returns = rng.standard_normal((count, rows + horizon), dtype="f4")
    returns[:, 1:] += lean * guess[:, :-1]
    price = returns.cumsum(axis=1, dtype="f8")
    ahead = price[:, horizon:] - price[:, :-horizon]  # the returns after bar t, up to bar t + horizon
    hit = (ahead > 0) == (guess[:, :rows] > 0)
    return [row.tobytes().decode("ascii") for row in (hit + ord("0")).astype("u1")]


def least_wrong(rows, right, allowed, noise_first):
    """The least that any rule can get wrong when each row is a separate toss, in 1,000 ideas. By the lemma of Neyman
    and Pearson no rule beats a line drawn through the number of hits. `allowed` is the limit for the other mistake."""
    def tail(p):  # chance of k hits or more, for every k
        found, total = [0.0] * (rows + 2), 0.0
        for k in range(rows, -1, -1):
            total += math.exp(math.lgamma(rows + 1) - math.lgamma(k + 1) - math.lgamma(rows - k + 1)
                              + k * math.log(p) + (rows - k) * math.log(1 - p))
            found[k] = total
        return found
    noise, real = tail(0.5), tail(right)
    best = 1.0
    for k in range(rows + 1):  # say yes from k + 1 hits on, and at k hits for a share of the ideas
        if noise_first and noise[k + 1] <= allowed <= noise[k]:
            share = (allowed - noise[k + 1]) / (noise[k] - noise[k + 1])
            best = 1 - real[k + 1] - share * (real[k] - real[k + 1])
        if not noise_first and real[k + 1] <= 1 - allowed <= real[k]:
            share = (1 - allowed - real[k + 1]) / (real[k] - real[k + 1])
            best = noise[k + 1] + share * (noise[k] - noise[k + 1])
    return 1000 * best


def own_gate(ctx):
    try:
        import numpy as np
    except ImportError:
        raise Fail("This test needs numpy, which was installed with scikit-learn in stage 11. "
                   "Run: pip install -r courses/backtester/requirements.txt") from None
    clear = [(1, "1" * 300), (1, "01" * 150), (1, "0" * 300), (5, "1" * 2000), (5, "0" * 2000), (5, "0110" * 500)]
    want = [True, False, False, True, False, False]
    got = run_gate(ctx, "clear.txt", clear, "six clear cases: always right, right half the time, never right")
    for (h, hits), w, g in zip(clear, want, got):
        if w != g:
            raise Fail(f"`gate` answered `{'yes' if g else 'no'}` for {len(hits)} rows with H = {h} of which "
                       f"{hits.count('1')} were right. No rule should get this one wrong.", "yes" if w else "no",
                       "yes" if g else "no")
    rng = np.random.default_rng(ctx.rng.randrange(1 << 30))
    for rows, horizon, lean, right in LOADS:
        ideas = [(False, h) for h in ideas_hits(np, rng, IDEAS, rows, horizon, 0.0)]
        ideas += [(True, h) for h in ideas_hits(np, rng, IDEAS, rows, horizon, lean)]
        ctx.rng.shuffle(ideas)
        load = f"{rows:,} rows, H = {horizon}"
        said = run_gate(ctx, f"ideas_{rows}.txt", [(horizon, h) for _, h in ideas], f"{2 * IDEAS} invented ideas, {load}")
        passed = 1000 * sum(yes and not real for yes, (real, _) in zip(said, ideas)) / IDEAS
        missed = 1000 * sum(real and not yes for yes, (real, _) in zip(said, ideas)) / IDEAS
        floors = (None, None)
        if horizon == 1:  # the rows are separate only here
            floors = (least_wrong(rows, right, MISSED_LIMIT / 1000, False), least_wrong(rows, right, NOISE_LIMIT / 1000, True))
            if missed > MISSED_LIMIT:  # the floors hold for a rule that stays within the other limit
                floors = (None, floors[1])
            if passed > NOISE_LIMIT:
                floors = (floors[0], None)
        ctx.measure(f"noise let through ({load})", max(passed, floors[0] or 0), "of 1,000", floors[0], NOISE_LIMIT,
                    think="How far does the share of hits move by luck alone, with this many rows? How many of these rows "
                          "tell you something new?")
        ctx.measure(f"signals missed ({load})", max(missed, floors[1] or 0), "of 1,000", floors[1], MISSED_LIMIT,
                    think="How many hits does your rule ask for, and how many would a real signal of this size bring?")


def run(ctx):
    signal_seeds = [ctx.rng.randrange(10**9) for _ in range(3)]
    noise_seeds = [ctx.rng.randrange(10**9) for _ in range(3)]

    for i, seed in enumerate(signal_seeds, 1):
        train_xs, train_ys = make_band_data(seed, N_TRAIN)
        test_xs, test_ys = make_band_data(seed + 10007, N_TEST_SIGNAL)
        label = f"planted non-linear signal (abs(f1) < 0.5, 10% flip, trial {i})"
        ran, signal_line, _, preds = run_case(ctx, f"sig_{i}", label, train_xs, train_ys, test_xs)
        if signal_line != "signal yes":
            raise Fail(
                f"`{ran}` printed `{signal_line}` for {label}, expected `signal yes` "
                "(a non-linear model is right on about 9 of 10 held-out rows here).",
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
        ran, _, hits, _ = run_case(ctx, f"noise_{i}", label, train_xs, train_ys, test_xs)
        # luck moves this share by about 0.011, so 0.06 is out of its reach
        share = hits.count("1") / len(hits)
        if abs(share - 0.5) > 0.06:
            raise Fail(
                f"`{ran}` printed hits for {label} of which {share:.3f} are 1. Nobody can predict a coin, so these rows "
                "were not held out from the model that was asked about them.",
                "a share of 1s near 0.5",
                f"{share:.3f}",
            )
    own_gate(ctx)
