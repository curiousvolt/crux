"""Stage 4: portfolio. `portfolio BARS ORDERS CASH` tracks position, cash, and equity per bar."""
import datetime
import re
from collections import defaultdict

from crux_test import Fail

HEADER = "date,open,high,low,close,volume"
LINE_RE = re.compile(r"\d{4}-\d{2}-\d{2} -?\d+ -?\d+\.\d{2} -?\d+\.\d{2}")
TOL = 0.01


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


def expected_rows(bars, orders, starting_cash):
    sorted_bars = sorted(bars, key=lambda b: b[0])
    index_by_date = {b[0]: i for i, b in enumerate(sorted_bars)}
    fills = []
    for order_idx, (date_s, side, qty) in enumerate(orders):
        bar_idx = index_by_date[date_s]
        if bar_idx + 1 >= len(sorted_bars):
            continue
        next_bar = sorted_bars[bar_idx + 1]
        fills.append((next_bar[0], order_idx, side, qty, next_bar[1]))
    fills.sort(key=lambda item: (item[0], item[1]))

    fills_by_date = defaultdict(list)
    for fill_date, _, side, qty, fill_price in fills:
        fills_by_date[fill_date].append((side, qty, fill_price))

    position = 0
    cash = float(starting_cash)
    rows = []
    for date_s, _open_p, _high_p, _low_p, close_p, _vol in sorted_bars:
        for side, qty, fill_price in fills_by_date[date_s]:
            if side == "buy":
                position += qty
                cash -= qty * fill_price
            else:
                position -= qty
                cash += qty * fill_price
        equity = cash + position * close_p
        rows.append((date_s, position, cash, equity))
    return rows


def format_rows(rows):
    return [f"{d} {pos} {cash:.2f} {eq:.2f}" for d, pos, cash, eq in rows]


def check(ctx, index, label, bars, orders, starting_cash):
    bars_path = ctx.write(f"bars_{index}.csv", format_bars_csv(bars).encode("utf-8"))
    orders_text = "\n".join(f"{d} {side} {qty}" for d, side, qty in orders)
    if orders_text:
        orders_text += "\n"
    orders_path = ctx.write(f"orders_{index}.txt", orders_text.encode("utf-8"))
    cash_arg = f"{starting_cash:.2f}"
    ran = f"portfolio {bars_path.name} {orders_path.name} {cash_arg}"
    res = ctx.run("portfolio", bars_path, orders_path, cash_arg, about=label)
    lines = res.lines()

    for line_no, line in enumerate(lines, 1):
        if not LINE_RE.fullmatch(line):
            raise Fail(
                f"`{ran}` printed a line in the wrong format for {label} "
                f"(line {line_no}: {line[:80]!r}).",
                "date position cash equity (integer position, cash and equity with 2 decimals)",
                cut_lines(lines),
            )

    # Invariant, checked on the printed numbers alone: equity is cash plus position times that day's close.
    # This holds whatever the fill prices are, so it does not depend on how fills were priced.
    close_by_date = {b[0]: b[4] for b in bars}
    for line_no, line in enumerate(lines, 1):
        date_s, pos_s, cash_s, eq_s = line.split()
        if date_s not in close_by_date:
            continue  # an unknown date is reported by the exact check below
        identity = float(cash_s) + int(pos_s) * close_by_date[date_s]
        if abs(identity - float(eq_s)) > 0.011:  # cash and equity are each rounded to 2 decimals
            raise Fail(
                f"`{ran}` printed equity {eq_s} on {date_s} for {label}, but cash {cash_s} plus "
                f"position {pos_s} marked at that day's close does not add up to it.",
                f"equity = cash + position * close = {identity:.2f}",
                cut_lines(lines),
            )

    want_rows = expected_rows(bars, orders, starting_cash)
    want_lines = format_rows(want_rows)

    if len(lines) != len(want_rows):
        raise Fail(
            f"`{ran}` printed {len(lines)} lines for {label}, expected {len(want_rows)} (one per bar).",
            cut_lines(want_lines),
            cut_lines(lines),
        )

    bar_by_date = {b[0]: b for b in bars}
    for line_no, (line, (want_d, want_pos, want_cash, want_eq)) in enumerate(zip(lines, want_rows), 1):
        got_d, got_pos_s, got_cash_s, got_eq_s = line.split()
        got_pos = int(got_pos_s)
        got_cash = float(got_cash_s)
        got_eq = float(got_eq_s)
        if got_d != want_d:
            raise Fail(
                f"`{ran}` printed the wrong date on line {line_no} for {label}.",
                cut_lines(want_lines),
                cut_lines(lines),
            )
        if got_pos != want_pos:
            raise Fail(
                f"`{ran}` printed position {got_pos} on {want_d} for {label}, expected {want_pos}.",
                cut_lines(want_lines),
                cut_lines(lines),
            )
        if abs(got_cash - want_cash) > TOL + 1e-9:
            raise Fail(
                f"`{ran}` printed cash {got_cash:.2f} on {want_d} for {label}, expected {want_cash:.2f}.",
                cut_lines(want_lines),
                cut_lines(lines),
            )
        if abs(got_eq - want_eq) > TOL + 1e-9:
            hint = ""
            bar = bar_by_date[want_d]
            open_eq = want_cash + want_pos * bar[1]
            abs_eq = want_cash + abs(want_pos) * bar[4]
            if want_pos != 0 and abs(got_eq - open_eq) <= TOL + 1e-9:
                hint = " The equity matches the position marked at the bar's open, not its close."
            elif want_pos < 0 and abs(got_eq - abs_eq) <= TOL + 1e-9:
                hint = " The equity for a short position is higher than the position value allows."
            raise Fail(
                f"`{ran}` printed equity {got_eq:.2f} on {want_d} for {label}, expected {want_eq:.2f}.{hint}",
                cut_lines(want_lines),
                cut_lines(lines),
            )


def make_random_bars(rng, count, start_date):
    bars = []
    current = start_date
    price_c = rng.randint(5000, 20000)
    for _ in range(count):
        gap = rng.randint(1, 4)
        current += datetime.timedelta(days=gap)
        open_c = max(500, price_c + rng.randint(-300, 300))
        delta = rng.choice([d for d in range(-400, 401) if d != 0])
        close_c = max(500, open_c + delta)
        low_c = max(100, min(open_c, close_c) - rng.randint(1, 200))
        high_c = max(open_c, close_c) + rng.randint(1, 200)
        vol = rng.randint(100, 500000)
        bars.append((current.isoformat(), open_c / 100.0, high_c / 100.0, low_c / 100.0, close_c / 100.0, vol))
        price_c = close_c
    return bars


def run(ctx):
    rng = ctx.rng

    worked_bars = [
        ("2024-01-02", 101.00, 105.00, 100.00, 103.00, 1000),
        ("2024-01-03", 104.00, 106.00, 101.00, 105.00, 1200),
        ("2024-01-04", 106.00, 108.00, 100.00, 101.00, 900),
        ("2024-01-05", 100.00, 103.00, 98.00, 99.00, 800),
    ]
    worked_orders = [
        ("2024-01-02", "buy", 10),
        ("2024-01-03", "sell", 15),
        ("2024-01-05", "buy", 5),
    ]

    single_bar = [("2024-02-01", 50.00, 52.00, 49.00, 51.00, 400)]
    single_bar_orders = [("2024-02-01", "buy", 10), ("2024-02-01", "sell", 5)]

    no_limit_bars = [
        ("2024-03-01", 100.00, 105.00, 98.00, 103.00, 1000),
        ("2024-03-04", 110.00, 115.00, 108.00, 112.00, 1000),
        ("2024-03-05", 120.00, 130.00, 118.00, 128.00, 1000),
        ("2024-03-06", 150.00, 160.00, 148.00, 155.00, 1000),
    ]
    # First go long far beyond CASH (negative cash), then flip deeply short into a price spike (negative equity).
    no_limit_orders = [
        ("2024-03-01", "buy", 50),
        ("2024-03-04", "sell", 150),
        ("2024-03-06", "buy", 20),
    ]

    unsorted_bars = [
        ("2024-07-08", 207.25, 210.00, 205.00, 209.00, 1100),
        ("2024-07-03", 200.10, 204.00, 199.00, 203.25, 1500),
        ("2024-07-09", 210.00, 212.00, 208.50, 211.50, 1000),
        ("2024-07-05", 205.50, 208.00, 204.00, 206.75, 1300),
    ]
    unsorted_orders = [
        ("2024-07-05", "sell", 12),
        ("2024-07-03", "buy", 7),
        ("2024-07-09", "buy", 100),
        ("2024-07-03", "sell", 20),
        ("2024-07-08", "buy", 9),
    ]

    rand_bars = make_random_bars(rng, 80, datetime.date(2024, 1, 1))
    dates = [b[0] for b in rand_bars]
    rand_orders = [
        (dates[0], "buy", rng.randint(1, 50)),
        (dates[1], "sell", rng.randint(60, 120)),
        (dates[-2], "sell", rng.randint(1, 40)),
        (dates[-1], "buy", rng.randint(1, 40)),
    ]
    for _ in range(96):
        rand_orders.append((rng.choice(dates), rng.choice(["buy", "sell"]), rng.randint(1, 80)))
    rng.shuffle(rand_orders)

    cases = [
        ("a small example (long, flip to short, last-bar order ignored)", worked_bars, worked_orders, 10000.00),
        ("an empty ORDERS file (flat position, constant cash and equity)", worked_bars, [], 10000.00),
        ("a single-bar BARS file where all orders are on the last bar", single_bar, single_bar_orders, 5000.50),
        ("negative cash and negative equity with no cash/margin limit", no_limit_bars, no_limit_orders, 1000.00),
        ("unsorted BARS rows, weekend/holiday gaps, and same-date order ties", unsorted_bars, unsorted_orders, 0.00),
        ("80 bars with multi-day gaps and 100 shuffled orders", rand_bars, rand_orders, 12345.67),
    ]
    for index, (label, bars, orders, cash) in enumerate(cases):
        check(ctx, index, label, bars, orders, cash)
