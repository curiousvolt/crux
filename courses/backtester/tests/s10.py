"""Stage 10: walk-forward. `splits BARS H TRAIN TEST GAP` prints purged, gapped rolling folds, and `plan BARS H GAP`
prints folds of the learner's own choice.

The decision is that plan. Two costs pull against each other: the rows a model is trained on, and the part of the
signal that is lost because the model learned from too few rows or from old ones. The test fits the same linear model
on every fold, on series that it invents: in one the relation never changes, in the other it changes every 600 bars."""
import datetime
import math
import random
import re

from crux_test import Fail

HEADER = "date,open,high,low,close,volume"
LINE_RE = re.compile(r"\d+ \d{4}-\d{2}-\d{2} \d{4}-\d{2}-\d{2} \d{4}-\d{2}-\d{2} \d{4}-\d{2}-\d{2}")


def cut_lines(lines, limit=14):
    lines = list(lines)
    text = "\n".join(lines[:limit])
    if len(lines) > limit:
        text += f"\n... ({len(lines)} lines in total)"
    return text if lines else "(nothing)"


def format_bars_csv(bars):
    rows = [HEADER]
    for date_s, open_p, high_p, low_p, close_p, vol in bars:
        rows.append(f"{date_s},{open_p:.2f},{high_p:.2f},{low_p:.2f},{close_p:.2f},{vol}")
    return "\n".join(rows) + "\n"


def expected_splits(bars, horizon, train_size, test_size, gap):
    n = len(bars)
    n_samples = n - horizon
    out = []
    k = 0
    while True:
        s = train_size + k * test_size
        if s > n - 1 - horizon:
            break
        test_end = min(s + test_size, n_samples) - 1
        max_train = s - horizon - gap
        if max_train >= 0:
            train_start = max(0, max_train - train_size + 1)
            out.append(f"{k} {bars[train_start][0]} {bars[max_train][0]} {bars[s][0]} {bars[test_end][0]}")
        k += 1
    return out


def check(ctx, index, label, bars, horizon, train_size, test_size, gap):
    bars_path = ctx.write(f"bars_{index}.csv", format_bars_csv(bars).encode("utf-8"))
    ran = f"splits {bars_path.name} {horizon} {train_size} {test_size} {gap}"
    res = ctx.run("splits", bars_path, str(horizon), str(train_size), str(test_size), str(gap), about=label)
    lines = res.lines()
    want = expected_splits(bars, horizon, train_size, test_size, gap)

    for line_no, line in enumerate(lines, 1):
        if not LINE_RE.fullmatch(line):
            raise Fail(
                f"`{ran}` printed a line in the wrong format for {label} "
                f"(line {line_no}: {line[:80]!r}).",
                "k train_first train_last test_first test_last (single spaces)",
                cut_lines(lines),
            )

    # Invariant, checked on the printed dates alone: every training window must end at least
    # H + GAP bars before its test window starts, and the windows must be in time order.
    date_index = {b[0]: i for i, b in enumerate(bars)}
    for line_no, line in enumerate(lines, 1):
        k_s, tr_first, tr_last, te_first, te_last = line.split()
        if any(d not in date_index for d in (tr_first, tr_last, te_first, te_last)):
            raise Fail(
                f"`{ran}` printed a date that is not in BARS on line {line_no} for {label}.",
                cut_lines(want),
                cut_lines(lines),
            )
        i_first, i_last = date_index[tr_first], date_index[tr_last]
        s_test, e_test = date_index[te_first], date_index[te_last]
        if not (i_first <= i_last and i_last < s_test and s_test <= e_test):
            raise Fail(
                f"`{ran}` printed fold {k_s} out of time order for {label}: "
                f"train {tr_first}..{tr_last}, test {te_first}..{te_last}.",
                cut_lines(want),
                cut_lines(lines),
            )
        if i_last + horizon + gap > s_test:
            raise Fail(
                f"`{ran}` printed fold {k_s} for {label} whose training window ends at {tr_last}, "
                f"too close to the test window that starts at {te_first}: fewer than "
                f"{horizon + gap} bars separate them (horizon {horizon} plus gap {gap}).",
                cut_lines(want),
                cut_lines(lines),
            )

    if lines == want:
        return

    hint = ""
    if lines and want:
        got_first = lines[0].split()
        want_first = want[0].split()
        if got_first[0] == "0" and want_first[0] != "0":
            hint = " The fold numbers do not match the expected sequence."
        elif len(lines) == len(want) and got_first[1] == bars[0][0] and want_first[1] != bars[0][0]:
            hint = " The training window does not match the expected rolling window."
        elif got_first[2] > want_first[2]:
            hint = " The training window ends at a different bar than expected."
        elif got_first[2] < want_first[2]:
            hint = " The training window ends at a different bar than expected."
    elif not want and lines:
        hint = " Folds are printed where none should exist."

    raise Fail(
        f"`{ran}` printed the wrong folds for {label}.{hint}",
        cut_lines(want),
        cut_lines(lines),
    )


def make_bars(count, start_date, weekend_gaps=False):
    bars = []
    current = start_date
    for i in range(count):
        if i > 0:
            step = 1
            if weekend_gaps:
                current += datetime.timedelta(days=1)
                while current.weekday() >= 5:
                    current += datetime.timedelta(days=1)
            else:
                current += datetime.timedelta(days=step)
        price = 100.0 + (i % 7)
        bars.append((current.isoformat(), price, price + 2.0, price - 1.0, price + 0.5, 1000))
    return bars


N_BARS = 4000
HORIZON, GAP = 5, 5
FIRST_TEST = 260      # the first test window starts at this bar or before it
MIN_TRAIN = 20        # rows in the smallest training window
INPUTS = 4            # numbers the model fits
SIGNAL = 0.1          # variance of the predictable part of the target; the noise has variance 1
CHANGE = 600          # bars between two changes of the relation
REPEATS = 30          # series of each kind
ROWS_LIMIT = 40_000   # decision: training rows for one idea (see the lesson)
LOST_LIMIT = 66       # decision: percent of the predictable part that may be lost
THIN = 100 * INPUTS / SIGNAL  # a fit on m rows loses about THIN / m percent


def read_plan(ctx, bars, about):
    """Run `plan` and return its folds as (train_first, train_last, test_first, test_last), as bar numbers."""
    path = ctx.write("bars_plan.csv", format_bars_csv(bars).encode("utf-8"))
    ran = f"plan {path.name} {HORIZON} {GAP}"
    lines = ctx.run("plan", path, str(HORIZON), str(GAP), about=about).lines()
    if not lines:
        raise Fail(f"`{ran}` printed nothing for {about}.", "one line for each fold", "(nothing)")
    number = {b[0]: i for i, b in enumerate(bars)}
    last = len(bars) - 1 - HORIZON
    folds = []

    def bad(message, expected=None):
        raise Fail(f"`{ran}`, line {len(folds) + 1}: {message}", expected, line)

    for line in lines:
        if not LINE_RE.fullmatch(line):
            bad("this line has the wrong format.", "k train_first train_last test_first test_last (single spaces)")
        k, *dates = line.split()
        if any(d not in number for d in dates):
            bad("it holds a date that is not in BARS.")
        a, b, s, e = (number[d] for d in dates)
        if int(k) != len(folds):
            bad(f"the folds are numbered from 0 without a gap, so this one is number {len(folds)}.")
        if not (a <= b < s <= e):
            bad("the training window must come before the test window, and each must run forward in time.")
        if b + HORIZON + GAP > s:
            bad(f"the label of the last training bar is not known {GAP} bars before the test window starts. This is the "
                f"rule of `splits`: train_last + H + GAP <= test_first.",
                f"train_last at bar {s - HORIZON - GAP} or earlier")
        if b - a + 1 < MIN_TRAIN:
            bad(f"the training window has {b - a + 1} bars.", f"at least {MIN_TRAIN} bars")
        if folds and s != folds[-1][3] + 1:
            bad("each test window must start at the bar after the one before it, so that every bar is tested once.",
                f"test_first at bar {folds[-1][3] + 1}")
        if not folds and s > FIRST_TEST:
            bad(f"the first test window starts at bar {s}. The first {FIRST_TEST} bars are the most that may go untested.",
                f"test_first at bar {FIRST_TEST} or earlier")
        folds.append((a, b, s, e))
    if folds[-1][3] != last:
        raise Fail(f"`{ran}`: the last test window ends at bar {folds[-1][3]}, but the last bar with a label is {last}.",
                   f"test_last at bar {last}", lines[-1])
    return folds


def solve(matrix, right):
    """Gaussian elimination for the small symmetric system of one fit."""
    m = [row + [r] for row, r in zip(matrix, right)]
    k = len(m)
    for c in range(k):
        for r in range(c + 1, k):
            f = m[r][c] / m[c][c]
            for j in range(c, k + 1):
                m[r][j] -= f * m[c][j]
    out = [0.0] * k
    for r in range(k - 1, -1, -1):
        out[r] = (m[r][k] - sum(m[r][j] * out[j] for j in range(r + 1, k))) / m[r][r]
    return out


def percent_lost(rng, folds, change):
    """Percent of the predictable part of the target that a linear model loses with these folds, on one invented
    series. The model is fitted by least squares on the rows of each training window. `change` is the number of bars
    after which two of the four numbers in the relation change their sign, or None when it never changes."""
    size = math.sqrt(SIGNAL / INPUTS)
    pairs = [(i, j) for i in range(INPUTS) for j in range(i, INPUTS)]
    totals = [[0.0] * (len(pairs) + INPUTS)]  # running sums of x_i * x_j and of x_i * y
    relations, now = [], None
    gauss = rng.gauss
    for t in range(N_BARS):
        if now is None:
            now = [rng.choice((-size, size)) for _ in range(INPUTS)]
        elif change and t % change == 0:
            turned = rng.sample(range(INPUTS), INPUTS // 2)
            now = [-b if i in turned else b for i, b in enumerate(now)]
        relations.append(now)
        x = [gauss(0, 1) for _ in range(INPUTS)]
        y = sum(b * v for b, v in zip(now, x)) + gauss(0, 1)
        last = totals[-1]
        totals.append([s + x[i] * x[j] for s, (i, j) in zip(last, pairs)] +
                      [s + v * y for s, v in zip(last[len(pairs):], x)])
    lost = tested = 0
    for a, b, s, e in folds:
        sums = [q - p for p, q in zip(totals[a], totals[b + 1])]
        matrix = [[0.0] * INPUTS for _ in range(INPUTS)]
        for value, (i, j) in zip(sums, pairs):
            matrix[i][j] = matrix[j][i] = value
        weights = solve(matrix, sums[len(pairs):])
        while s <= e:  # the relation is the same up to the next change, so these bars are done in one step
            stop = min(e, (s // change + 1) * change - 1) if change else e
            lost += (stop - s + 1) * sum((w - r) ** 2 for w, r in zip(weights, relations[s]))
            tested += stop - s + 1
            s = stop + 1
    return 100 * lost / tested / SIGNAL


def least_lost(folds, change):
    """No plan can lose less, on average. It may use all the rows there are at each bar, and knows when the relation
    changes. Of m rows since the change and j older ones, too few rows cost THIN / (m + j), and the older ones pull the
    result towards a relation that is gone by at least their share, squared."""
    total, bars = 0.0, range(folds[0][2], folds[-1][3] + 1)
    for t in bars:
        m = t % change + 1 if change else t
        old = range(0, max(1, t - m), 10) if change else (0,)
        total += min(THIN / (m + j) + 100 * (j / (m + j)) ** 2 for j in old)
    return total / len(bars)


def own_plan(ctx):
    bars = make_bars(N_BARS, datetime.date(2010, 1, 1))
    read_plan(ctx, make_bars(300, datetime.date(2010, 1, 1)), "300 bars")
    folds = read_plan(ctx, bars, f"{N_BARS:,} bars")
    rows = sum(b - a + 1 for a, b, _, _ in folds)
    seed = ctx.rng.randrange(1 << 30)
    found = []
    for name, change in (("the relation never changes", None), (f"it changes every {CHANGE} bars", CHANGE)):
        rng = random.Random(seed)
        lost = sum(percent_lost(rng, folds, change) for _ in range(REPEATS)) / REPEATS
        floor = least_lost(folds, change)
        found.append((name, max(lost, floor), floor))
    # a plan that loses at most this much has at least one fit with this many rows
    floor = max(1, int(THIN / max(LOST_LIMIT, *(lost for _, lost, _ in found))))
    ctx.measure(f"training rows for {N_BARS:,} bars", rows, "rows", floor, ROWS_LIMIT,
                think="How many of the rows in one training window were already in the window before it?")
    for name, lost, floor in found:
        ctx.measure(f"signal lost when {name}", lost, "percent", floor, LOST_LIMIT,
                    think="A model loses signal when its window holds too few rows, and when it holds rows from before a "
                          "change. Which of the two is it here?")


def run(ctx):
    rng = ctx.rng

    worked_bars = make_bars(13, datetime.date(2024, 2, 5), weekend_gaps=False)
    trading_bars = make_bars(40, datetime.date(2024, 1, 2), weekend_gaps=True)

    cases = [
        ("a small example (n=13, H=3, TRAIN=3, TEST=2, GAP=1; skips k=0, partial train, rolling, partial test)", worked_bars, 3, 3, 2, 1),
        ("an empty BARS CSV (prints nothing)", [], 1, 2, 2, 0),
        ("too few bars for any labelled sample (n=3, H=3)", worked_bars[:3], 3, 1, 1, 0),
        ("no test sample after TRAIN (n=5, H=2, TRAIN=3, TEST=1, GAP=0)", worked_bars[:5], 2, 3, 1, 0),
        ("all folds skipped due to H+GAP (n=10, H=5, TRAIN=2, TEST=1, GAP=4)", worked_bars[:10], 5, 2, 1, 4),
        ("GAP=0 with H=2 and k=0 eligible (n=12, H=2, TRAIN=4, TEST=3, GAP=0)", worked_bars[:12], 2, 4, 3, 0),
        ("GAP=0 with H=1 contiguous boundary (n=12, H=1, TRAIN=3, TEST=2, GAP=0)", worked_bars[:12], 1, 3, 2, 0),
        ("multiple skipped leading folds (k starts at 3, weekend gaps)", trading_bars[:25], 4, 3, 2, 5),
        ("exact multiple of TEST on 40 trading bars (rolling window)", trading_bars, 2, 5, 3, 2),
        ("partial last fold on 40 trading bars (H=3, TRAIN=6, TEST=5, GAP=0)", trading_bars, 3, 6, 5, 0),
        ("GAP=10 on 40 trading bars with H=1", trading_bars, 1, 8, 4, 10),
    ]

    for i in range(6):
        n = rng.randint(15, 60)
        bars = make_bars(n, datetime.date(2023, 6, 1) + datetime.timedelta(days=i * 10), weekend_gaps=True)
        h = rng.randint(1, 8)
        train_sz = rng.randint(1, 12)
        test_sz = rng.randint(1, 8)
        gap = rng.randint(0, 6)
        cases.append((f"random case {i + 1} (n={n}, H={h}, TRAIN={train_sz}, TEST={test_sz}, GAP={gap})", bars, h, train_sz, test_sz, gap))

    for index, (label, bars, h, train_sz, test_sz, gap) in enumerate(cases):
        check(ctx, index, label, bars, h, train_sz, test_sz, gap)
    own_plan(ctx)
