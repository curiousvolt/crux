"""Stage 8: features. `features BARS` prints causal rolling features for each bar t >= 10."""
import datetime
import re
import statistics

from crux_test import Fail

HEADER = "date,open,high,low,close,volume"
COLS = ["ret1", "mom5", "vol10", "sma_gap"]
LINE_RE = re.compile(r"\d{4}-\d{2}-\d{2} -?\d+\.\d{6} -?\d+\.\d{6} \d+\.\d{6} -?\d+\.\d{6}")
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


def expected_features(bars):
    closes = [b[4] for b in bars]
    rets = [None] + [closes[i] / closes[i - 1] - 1.0 for i in range(1, len(closes))]
    out = []
    for t in range(10, len(bars)):
        ret1 = rets[t]
        mom5 = closes[t] / closes[t - 5] - 1.0
        vol10 = statistics.stdev(rets[t - 9 : t + 1])
        sma10 = sum(closes[t - 9 : t + 1]) / 10.0
        sma_gap = closes[t] / sma10 - 1.0
        out.append((bars[t][0], ret1, mom5, vol10, sma_gap))
    return out


def format_expected(rows):
    return [f"{d} {r:.6f} {m:.6f} {v:.6f} {g:.6f}" for d, r, m, v, g in rows]


def check(ctx, index, label, bars):
    bars_path = ctx.write(f"bars_{index}.csv", format_bars_csv(bars).encode("utf-8"))
    ran = f"features {bars_path.name}"
    res = ctx.run("features", bars_path, about=label)
    lines = res.lines()
    want = expected_features(bars)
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
                "date ret1 mom5 vol10 sma_gap (6 decimal places, vol10 >= 0, single spaces)",
                cut_lines(lines),
            )

    closes = [b[4] for b in bars]
    rets = [None] + [closes[i] / closes[i - 1] - 1.0 for i in range(1, len(closes))]
    for line_no, (line, (want_d, want_r, want_m, want_v, want_g)) in enumerate(zip(lines, want), 1):
        parts = line.split()
        got_d = parts[0]
        got_vals = [float(p) for p in parts[1:]]
        want_vals = [want_r, want_m, want_v, want_g]
        t = 10 + line_no - 1

        if got_d != want_d:
            raise Fail(
                f"`{ran}` printed date {got_d} on line {line_no} for {label}, expected {want_d}.",
                cut_lines(want_lines),
                cut_lines(lines),
            )

        for col_name, got_val, want_val in zip(COLS, got_vals, want_vals):
            if abs(got_val - want_val) <= TOL:
                continue
            hint = ""
            if col_name == "vol10" and want_val > 0:
                pstdev_val = statistics.pstdev(rets[t - 9 : t + 1])
                if abs(got_val - pstdev_val) <= TOL:
                    hint = " Did you use ddof=0 (statistics.pstdev) instead of ddof=1 (statistics.stdev)?"
                elif len(rets) > 11 and abs(got_val - statistics.stdev(rets[1:])) <= TOL:
                    hint = " Look-ahead leak: vol10 must use only the 10 trailing returns t-9..t, not the whole series."
            elif col_name == "sma_gap":
                end = min(len(closes), t + 6)
                start = max(0, end - 10)
                if start != t - 9 and abs(got_val - (closes[t] / (sum(closes[start:end]) / (end - start)) - 1.0)) <= TOL:
                    hint = " Look-ahead leak: sma_gap must use only the 10 trailing closes t-9..t, not a centered window."
            raise Fail(
                f"`{ran}` returned the wrong `{col_name}` on line {line_no} ({got_d}) for {label}: "
                f"expected {want_val:.6f}, got {got_val:.6f}.{hint}",
                cut_lines(want_lines),
                cut_lines(lines),
            )

    return lines


def make_bars_from_closes(closes, start_date, gap_days=None):
    bars = []
    current = start_date
    for i, close_p in enumerate(closes):
        if i > 0:
            current += datetime.timedelta(days=gap_days[i] if gap_days else 1)
        open_p = round(close_p * 0.99, 2)
        low_p = round(min(open_p, close_p) - 1.0, 2)
        high_p = round(max(open_p, close_p) + 1.0, 2)
        bars.append((current.isoformat(), max(0.01, open_p), high_p, max(0.01, low_p), close_p, 1000))
    return bars


def make_random_bars(rng, count, start_date):
    bars = []
    current = start_date
    price_c = rng.randint(5000, 18000)
    for _ in range(count):
        current += datetime.timedelta(days=rng.randint(1, 3))
        open_c = max(500, price_c + rng.randint(-300, 300))
        delta = rng.choice([d for d in range(-350, 351) if d != 0])
        close_c = max(500, open_c + delta)
        low_c = max(100, min(open_c, close_c) - rng.randint(10, 250))
        high_c = max(open_c, close_c) + rng.randint(10, 250)
        vol = rng.randint(100, 50000)
        bars.append((current.isoformat(), open_c / 100.0, high_c / 100.0, low_c / 100.0, close_c / 100.0, vol))
        price_c = close_c
    return bars


def run(ctx):
    rng = ctx.rng

    worked_bars = make_bars_from_closes(
        [100.0] * 10 + [110.0, 121.0],
        datetime.date(2024, 1, 1),
    )
    alt_bars = make_bars_from_closes(
        [100.0, 110.0] * 7,
        datetime.date(2024, 2, 1),
        gap_days=[1, 1, 3, 1, 1, 1, 1, 3, 1, 1, 1, 1, 3, 1],
    )
    flat_bars = make_bars_from_closes([50.0] * 15, datetime.date(2024, 3, 1))
    min_bars = make_random_bars(rng, 11, datetime.date(2024, 4, 1))
    rand_bars = make_random_bars(rng, 60, datetime.date(2024, 5, 1))

    cases = [
        ("the worked example (10 flat closes then 110 and 121)", worked_bars),
        ("an empty BARS CSV (header only, prints nothing)", []),
        ("a 1-bar BARS CSV (fewer than 11 bars, prints nothing)", rand_bars[:1]),
        ("a 10-bar BARS CSV (fewer than 11 bars, prints nothing)", rand_bars[:10]),
        ("the minimum 11-bar BARS CSV (prints exactly 1 line)", min_bars),
        ("15 flat bars (all features 0.000000, no -0.000000)", flat_bars),
        ("14 alternating 100/110 bars with weekend gaps", alt_bars),
    ]
    for index, (label, bars) in enumerate(cases):
        check(ctx, index, label, bars)

    full_lines = check(ctx, "full", "60 random bars with multi-day gaps", rand_bars)

    # Truncation (causality) check: earlier lines must stay identical when future bars are removed.
    for cut in (11, 15, 30, 45):
        prefix = rand_bars[:cut]
        prefix_path = ctx.write(f"bars_trunc_{cut}.csv", format_bars_csv(prefix).encode("utf-8"))
        prefix_res = ctx.run("features", prefix_path, about=f"first {cut} bars (truncation check)")
        prefix_lines = prefix_res.lines()
        want_prefix = full_lines[: cut - 10]
        if prefix_lines != want_prefix:
            raise Fail(
                f"Look-ahead leak detected: running `features` on the first {cut} bars produced "
                "different output than the first "
                f"{cut - 10} lines of the full 60-bar run. "
                "No feature at bar t may read any bar after t.",
                cut_lines(want_prefix),
                cut_lines(prefix_lines),
            )
