"""Stage 10: walk-forward. `splits BARS H TRAIN TEST GAP` prints purged, gapped rolling folds."""
import datetime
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
