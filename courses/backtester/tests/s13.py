"""Stage 13: sizing. `size BARS SIGNALS MAXPOS COST` converts probabilities to net returns."""
import datetime
import re

from crux_test import Fail

HEADER = "date,open,high,low,close,volume"
BAR_LINE_RE = re.compile(r"\d{4}-\d{2}-\d{2} -?\d+\.\d{6} \d+\.\d{6} -?\d+\.\d{6}")
RET_LINE_RE = re.compile(r"total_return (-?\d+\.\d{6})")
TURN_LINE_RE = re.compile(r"total_turnover (\d+\.\d{6})")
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


def format_signals(signals):
    if not signals:
        return ""
    return "\n".join(f"{d} {p:.6f}" for d, p in signals) + "\n"


def expected_sizing(bars, signals_list, max_pos, cost_bps):
    signals = {d: float(f"{p:.6f}") for d, p in signals_list}
    cost_rate = cost_bps / 10000.0
    prev_w = 0.0
    equity = 1.0
    total_turnover = 0.0
    rows = []
    for t in range(len(bars) - 2):
        date_s = bars[t][0]
        if date_s in signals:
            w = max(-1.0, min(1.0, 2.0 * signals[date_s] - 1.0)) * max_pos
        else:
            w = 0.0
        turn = abs(w - prev_w)
        prev_w = w
        fwd = bars[t + 2][1] / bars[t + 1][1] - 1.0
        net = w * fwd - cost_rate * turn
        equity *= 1.0 + net
        total_turnover += turn
        rows.append((date_s, w, turn, net))
    return rows, equity - 1.0, total_turnover


def format_expected(rows, total_return, total_turnover):
    lines = [f"{d} {w:.6f} {tr:.6f} {net:.6f}" for d, w, tr, net in rows]
    lines.append(f"total_return {total_return:.6f}")
    lines.append(f"total_turnover {total_turnover:.6f}")
    return lines


def check(ctx, index, label, bars, signals_list, max_pos, cost_bps):
    bars_path = ctx.write(f"bars_{index}.csv", format_bars_csv(bars).encode("utf-8"))
    sig_path = ctx.write(f"signals_{index}.txt", format_signals(signals_list).encode("utf-8"))
    mp_arg = f"{max_pos:g}"
    cost_arg = f"{cost_bps:g}"
    ran = f"size {bars_path.name} {sig_path.name} {mp_arg} {cost_arg}"
    res = ctx.run("size", bars_path, sig_path, mp_arg, cost_arg, about=label)
    lines = res.lines()

    want_rows, want_ret, want_turn = expected_sizing(bars, signals_list, max_pos, cost_bps)
    want_lines = format_expected(want_rows, want_ret, want_turn)

    if len(lines) != len(want_lines):
        raise Fail(
            f"`{ran}` printed {len(lines)} lines for {label}, expected {len(want_lines)}.",
            cut_lines(want_lines),
            cut_lines(lines),
        )

    for i, (line, (wd, ww, wtr, wnet)) in enumerate(zip(lines[:-2], want_rows), 1):
        if not BAR_LINE_RE.fullmatch(line):
            raise Fail(
                f"`{ran}` printed line {i} in the wrong format for {label}: {line[:80]!r}.",
                "date weight turnover net (6 decimal places, turnover >= 0)",
                cut_lines(lines),
            )
        gd, gw_s, gtr_s, gnet_s = line.split()
        gw, gtr, gnet = float(gw_s), float(gtr_s), float(gnet_s)
        if gd != wd:
            raise Fail(
                f"`{ran}` printed date {gd} on line {i} for {label}, expected {wd}.",
                cut_lines(want_lines),
                cut_lines(lines),
            )
        if abs(gw - ww) > TOL:
            raise Fail(
                f"`{ran}` printed weight {gw:.6f} on line {i} ({gd}) for {label}, expected {ww:.6f}.",
                cut_lines(want_lines),
                cut_lines(lines),
            )
        if abs(gtr - wtr) > TOL:
            hint = ""
            if abs(gtr - abs(ww)) <= TOL:
                hint = " Turnover is charged on the full weight rather than on the change in weight."
            raise Fail(
                f"`{ran}` printed turnover {gtr:.6f} on line {i} ({gd}) for {label}, "
                f"expected {wtr:.6f}.{hint}",
                cut_lines(want_lines),
                cut_lines(lines),
            )
        if abs(gnet - wnet) > TOL:
            hint = ""
            t = i - 1
            no_cost_net = ww * (bars[t + 2][1] / bars[t + 1][1] - 1.0)
            same_bar_net = ww * (bars[t + 1][1] / bars[t][1] - 1.0) - (cost_bps / 10000.0) * wtr
            if cost_bps > 0 and abs(gnet - no_cost_net) <= TOL:
                hint = " Net return equals gross return: no cost was deducted."
            elif abs(gnet - same_bar_net) <= TOL:
                hint = " The return earned starts before the order could be filled."
            raise Fail(
                f"`{ran}` printed net {gnet:.6f} on line {i} ({gd}) for {label}, "
                f"expected {wnet:.6f}.{hint}",
                cut_lines(want_lines),
                cut_lines(lines),
            )

    ret_m = RET_LINE_RE.fullmatch(lines[-2])
    turn_m = TURN_LINE_RE.fullmatch(lines[-1])
    if not ret_m or not turn_m:
        raise Fail(
            f"`{ran}` printed invalid summary lines for {label}.",
            cut_lines(want_lines[-2:]),
            cut_lines(lines[-2:]),
        )

    got_ret = float(ret_m.group(1))
    got_turn = float(turn_m.group(1))
    if abs(got_ret - want_ret) > TOL:
        hint = ""
        sum_ret = sum(r[3] for r in want_rows)
        if abs(got_ret - sum_ret) <= TOL:
            hint = " total_return does not match the compounded product of the net returns."
        raise Fail(
            f"`{ran}` printed total_return {got_ret:.6f} for {label}, expected {want_ret:.6f}.{hint}",
            want_lines[-2],
            lines[-2],
        )
    if abs(got_turn - want_turn) > TOL:
        raise Fail(
            f"`{ran}` printed total_turnover {got_turn:.6f} for {label}, expected {want_turn:.6f}.",
            want_lines[-1],
            lines[-1],
        )


def make_random_bars(rng, count, start_date):
    bars = []
    current = start_date
    price_c = rng.randint(5000, 15000)
    for _ in range(count):
        current += datetime.timedelta(days=rng.randint(1, 3))
        open_c = max(500, price_c + rng.randint(-400, 400))
        close_c = max(500, open_c + rng.randint(-400, 400))
        low_c = max(100, min(open_c, close_c) - rng.randint(10, 200))
        high_c = max(open_c, close_c) + rng.randint(10, 200)
        bars.append((current.isoformat(), open_c / 100.0, high_c / 100.0, low_c / 100.0, close_c / 100.0, rng.randint(100, 50000)))
        price_c = close_c
    return bars


def run(ctx):
    rng = ctx.rng

    worked_bars = [
        ("2024-01-02", 100.00, 103.00, 99.00, 101.00, 1000),
        ("2024-01-03", 101.00, 105.00, 99.00, 104.00, 1000),
        ("2024-01-04", 110.00, 112.00, 108.00, 109.00, 1000),
        ("2024-01-05", 103.20, 107.00, 103.00, 105.00, 1000),
        ("2024-01-08", 106.59, 109.00, 104.00, 108.00, 1000),
    ]
    worked_signals = [
        ("2024-01-04", 0.25),
        ("2024-01-02", 0.75),
    ]

    hold_bars = make_random_bars(rng, 8, datetime.date(2024, 2, 1))
    hold_signals = [
        (hold_bars[0][0], 1.0),
        (hold_bars[1][0], 1.0),
        (hold_bars[2][0], 1.0),
        (hold_bars[3][0], 0.5),
        (hold_bars[4][0], 0.0),
        (hold_bars[5][0], 0.0),
        (hold_bars[6][0], 0.8),
        (hold_bars[7][0], 0.2),
    ]

    rand_bars = make_random_bars(rng, 40, datetime.date(2024, 3, 1))
    rand_signals = [(b[0], rng.random()) for b in rand_bars if rng.random() < 0.7]
    rng.shuffle(rand_signals)

    cases = [
        ("a small example (5 bars, unsorted signals, missing bar, MAXPOS=0.8, COST=25)", worked_bars, worked_signals, 0.8, 25.0),
        ("empty BARS (prints 0 total_return and 0 total_turnover)", [], [], 1.0, 10.0),
        ("too few bars (n=2, prints 0 totals)", worked_bars[:2], [("2024-01-02", 0.9)], 1.0, 10.0),
        ("empty SIGNALS file (stays flat)", worked_bars, [], 1.0, 15.0),
        ("repeated extreme signals and last-two-bar signals (MAXPOS=1, COST=20)", hold_bars, hold_signals, 1.0, 20.0),
        ("zero cost with leverage (MAXPOS=2, COST=0)", hold_bars, hold_signals, 2.0, 0.0),
        ("high cost (MAXPOS=0.5, COST=100)", hold_bars, hold_signals, 0.5, 100.0),
        ("40 random bars with shuffled partial signals (MAXPOS=1.5, COST=12.5)", rand_bars, rand_signals, 1.5, 12.5),
    ]
    for index, (label, bars, signals, max_pos, cost_bps) in enumerate(cases):
        check(ctx, index, label, bars, signals, max_pos, cost_bps)
