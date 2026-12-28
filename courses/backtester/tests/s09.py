"""Stage 9: labels. `labels BARS H` prints forward returns entering at o[t+1] and exiting at c[t+H]."""
import datetime
import re

from crux_test import Fail

HEADER = "date,open,high,low,close,volume"
LINE_RE = re.compile(r"\d{4}-\d{2}-\d{2} \d{4}-\d{2}-\d{2} -?\d+\.\d{6} [01]")
TOL = 0.000002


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


def expected_labels(bars, horizon):
    out = []
    for t in range(len(bars) - horizon):
        date_s = bars[t][0]
        entry_open = bars[t + 1][1]
        exit_date_s = bars[t + horizon][0]
        exit_close = bars[t + horizon][4]
        ret = exit_close / entry_open - 1.0
        up = 1 if ret > 0.0 else 0
        out.append((date_s, exit_date_s, ret, up))
    return out


def format_expected(rows):
    return [f"{d} {ex} {r:.6f} {u}" for d, ex, r, u in rows]


def check(ctx, index, label, bars, horizon):
    bars_path = ctx.write(f"bars_{index}.csv", format_bars_csv(bars).encode("utf-8"))
    ran = f"labels {bars_path.name} {horizon}"
    res = ctx.run("labels", bars_path, str(horizon), about=label)
    lines = res.lines()
    want = expected_labels(bars, horizon)
    want_lines = format_expected(want)

    if len(lines) != len(want):
        raise Fail(
            f"`{ran}` printed {len(lines)} lines for {label}, expected {len(want)}.",
            cut_lines(want_lines),
            cut_lines(lines),
        )

    for line_no, line in enumerate(lines, 1):
        if not LINE_RE.fullmatch(line):
            raise Fail(
                f"`{ran}` printed a line in the wrong format for {label} "
                f"(line {line_no}: {line[:80]!r}).",
                "date exit_date ret up (ret with 6 decimal places, up is 0 or 1)",
                cut_lines(lines),
            )

    for line_no, (line, (want_d, want_ex, want_ret, want_up)) in enumerate(zip(lines, want), 1):
        got_d, got_ex, got_ret_s, got_up_s = line.split()
        got_ret = float(got_ret_s)
        got_up = int(got_up_s)
        t = line_no - 1

        if got_d != want_d or got_ex != want_ex:
            hint = ""
            if got_d == want_d and t + horizon - 1 >= 0 and got_ex == bars[t + horizon - 1][0]:
                hint = " The exit bar does not match the holding horizon."
            raise Fail(
                f"`{ran}` printed wrong dates on line {line_no} for {label}: "
                f"expected `{want_d} {want_ex}`, got `{got_d} {got_ex}`.{hint}",
                cut_lines(want_lines),
                cut_lines(lines),
            )

        if abs(got_ret - want_ret) > TOL:
            hint = ""
            close_entry_ret = bars[t + horizon][4] / bars[t][4] - 1.0
            off_exit_ret = bars[t + horizon - 1][4] / bars[t + 1][1] - 1.0
            if abs(got_ret - close_entry_ret) <= TOL:
                hint = " The entry price does not match the fill rule for the decision bar."
            elif abs(got_ret - off_exit_ret) <= TOL:
                hint = " The exit price does not match the expected exit bar."
            raise Fail(
                f"`{ran}` printed ret {got_ret:.6f} on line {line_no} ({got_d}) for {label}, "
                f"expected {want_ret:.6f}.{hint}",
                cut_lines(want_lines),
                cut_lines(lines),
            )

        if got_up != want_up:
            hint = ""
            if want_ret == 0.0 and got_up == 1:
                hint = " A zero return is labelled as up."
            raise Fail(
                f"`{ran}` printed up={got_up} on line {line_no} ({got_d}) for {label}, "
                f"expected up={want_up} (ret={want_ret:.6f}).{hint}",
                cut_lines(want_lines),
                cut_lines(lines),
            )

    # Invariant: a label must depend only on bars up to its own exit. Labelling a shorter prefix of the
    # same bars must print exactly the first rows of the full output, because those labels are unchanged.
    cut = horizon + 1
    if len(bars) - cut > horizon + 1:
        prefix_path = ctx.write(f"bars_prefix_{index}.csv", format_bars_csv(bars[:-cut]).encode("utf-8"))
        prefix_lines = ctx.run("labels", prefix_path, str(horizon), about=f"{label} (shorter prefix)").lines()
        if prefix_lines != lines[: len(prefix_lines)] or len(prefix_lines) > len(lines):
            first_diff = next(
                (i for i, (a, b) in enumerate(zip(prefix_lines, lines)) if a != b),
                min(len(prefix_lines), len(lines)),
            )
            raise Fail(
                f"`labels` gives different labels for {label} depending on how many bars follow: "
                f"row {first_diff + 1} changes when the last {cut} bars are removed.",
                f"row {first_diff + 1} the same as in the full run",
                cut_lines(prefix_lines),
            )


def make_random_bars(rng, count, start_date):
    bars = []
    current = start_date
    price_c = rng.randint(5000, 18000)
    for _ in range(count):
        current += datetime.timedelta(days=rng.randint(1, 3))
        open_c = max(500, price_c + rng.randint(-500, 500))
        delta = rng.choice([d for d in range(-450, 451) if d != 0])
        close_c = max(500, open_c + delta)
        low_c = max(100, min(open_c, close_c) - rng.randint(10, 250))
        high_c = max(open_c, close_c) + rng.randint(10, 250)
        vol = rng.randint(100, 50000)
        bars.append((current.isoformat(), open_c / 100.0, high_c / 100.0, low_c / 100.0, close_c / 100.0, vol))
        price_c = close_c
    return bars


def run(ctx):
    rng = ctx.rng

    worked_bars = [
        ("2024-01-02", 100.00, 103.00, 99.00, 101.00, 1000),
        ("2024-01-03", 100.00, 106.00, 99.00, 104.00, 1000),
        ("2024-01-04", 105.00, 108.00, 104.00, 106.00, 1000),
        ("2024-01-05", 104.00, 107.00, 100.00, 105.00, 1000),
        ("2024-01-08", 106.00, 106.00, 98.00, 98.80, 1000),
    ]

    # Big overnight gaps where o[t+1] differs sharply from c[t], plus an exact-zero return at t=0.
    gap_bars = [
        ("2024-02-01", 100.00, 102.00, 99.00, 100.00, 500),
        ("2024-02-02", 110.00, 112.00, 108.00, 110.00, 500),
        ("2024-02-05", 90.00, 105.00, 89.00, 102.00, 500),
        ("2024-02-06", 120.00, 125.00, 118.00, 123.00, 500),
        ("2024-02-07", 80.00, 85.00, 79.00, 81.00, 500),
    ]

    # All exact zero returns (c[t+H] == o[t+1]) for H=3.
    zero_bars = [
        ("2024-03-01", 50.00, 55.00, 48.00, 52.00, 300),
        ("2024-03-04", 60.00, 62.00, 58.00, 61.00, 300),
        ("2024-03-05", 70.00, 75.00, 69.00, 74.00, 300),
        ("2024-03-06", 65.00, 66.00, 59.00, 60.00, 300),
        ("2024-03-07", 72.00, 73.00, 68.00, 70.00, 300),
        ("2024-03-08", 66.00, 67.00, 64.00, 65.00, 300),
    ]

    rand_bars = make_random_bars(rng, 50, datetime.date(2024, 4, 1))

    cases = [
        ("the worked example (H=2, positive, exact zero, negative, weekend gap)", worked_bars, 2),
        ("an empty BARS CSV (prints nothing)", [], 1),
        ("n == H (3 bars, H=3, prints nothing)", worked_bars[:3], 3),
        ("n < H (2 bars, H=5, prints nothing)", worked_bars[:2], 5),
        ("minimum n == H + 1 (4 bars, H=3, prints 1 line)", worked_bars[:4], 3),
        ("H=1 with big overnight gaps and exact-zero intraday bar", gap_bars, 1),
        ("H=3 where every return is exactly 0.000000 (up must be 0)", zero_bars, 3),
        ("50 random bars with H=1", rand_bars, 1),
        ("50 random bars with H=3", rand_bars, 3),
        ("50 random bars with H=5", rand_bars, 5),
        ("50 random bars with H=10", rand_bars, 10),
    ]
    for index, (label, bars, horizon) in enumerate(cases):
        check(ctx, index, label, bars, horizon)
