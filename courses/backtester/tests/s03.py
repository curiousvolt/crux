"""Stage 3: event-loop. `run BARS ORDERS` fills close decisions at the next bar's open."""
import datetime
import re

from crux_test import Fail

HEADER = "date,open,high,low,close,volume"
LINE_RE = re.compile(r"\d{4}-\d{2}-\d{2} (buy|sell) [1-9]\d* \d+\.\d{2}")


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


def expected_fills(bars, orders):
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
    return [f"{d} {side} {qty} {price:.2f}" for d, _, side, qty, price in fills]


def check(ctx, index, label, bars, orders):
    bars_path = ctx.write(f"bars_{index}.csv", format_bars_csv(bars).encode("utf-8"))
    orders_text = "\n".join(f"{d} {side} {qty}" for d, side, qty in orders)
    if orders_text:
        orders_text += "\n"
    orders_path = ctx.write(f"orders_{index}.txt", orders_text.encode("utf-8"))
    ran = f"run {bars_path.name} {orders_path.name}"
    res = ctx.run("run", bars_path, orders_path, about=label)
    lines = res.lines()

    for line_no, line in enumerate(lines, 1):
        if not LINE_RE.fullmatch(line):
            raise Fail(
                f"`{ran}` printed a line in the wrong format for {label} "
                f"(line {line_no}: {line[:80]!r}).",
                "fill_date side quantity price (price with 2 decimals, single spaces)",
                cut_lines(lines),
            )

    want = expected_fills(bars, orders)
    if lines == want:
        return

    if sorted(lines) == sorted(want):
        raise Fail(
            f"`{ran}` produced the right fills for {label}, but in the wrong order. "
            "Sort by fill_date, and keep ties in ORDERS file order (not sorted by side or quantity).",
            cut_lines(want),
            cut_lines(lines),
        )

    hint = ""
    sorted_bars = sorted(bars, key=lambda b: b[0])
    close_by_date = {b[0]: f"{b[4]:.2f}" for b in sorted_bars}
    open_by_date = {b[0]: f"{b[1]:.2f}" for b in sorted_bars}
    if lines and want:
        first_got = lines[0].split()
        first_want = want[0].split()
        if first_got[0] == first_want[0] and first_got[3] == close_by_date.get(first_got[0]):
            hint = " The price matches the fill bar's CLOSE instead of its OPEN."
        elif first_got[0] != first_want[0] and first_got[3] == close_by_date.get(first_got[0]):
            hint = " Look-ahead bias: orders must fill on the NEXT bar's open, not the same bar's close."
        elif first_got[0] != first_want[0] and first_got[3] == open_by_date.get(first_got[0]):
            hint = " Orders decided at close cannot fill on the same bar; use the NEXT bar's open."
    elif not want and lines:
        hint = " An order on the last bar (or an empty ORDERS file) must never produce a fill."

    raise Fail(
        f"`{ran}` printed the wrong fills for {label}.{hint}",
        cut_lines(want),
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
        ("2024-01-05", 100.00, 103.00, 99.00, 102.00, 1000),
        ("2024-01-08", 103.50, 106.00, 102.00, 105.00, 1200),
        ("2024-01-09", 104.00, 107.00, 103.00, 106.00, 900),
    ]
    worked_orders = [
        ("2024-01-08", "buy", 10),
        ("2024-01-05", "sell", 5),
        ("2024-01-09", "buy", 20),
        ("2024-01-05", "buy", 15),
    ]

    single_bar = [("2024-02-01", 50.00, 52.00, 49.00, 51.00, 400)]
    single_bar_orders = [("2024-02-01", "buy", 10), ("2024-02-01", "sell", 5)]

    holiday_bars = [
        ("2024-07-03", 200.10, 204.00, 199.00, 203.25, 1500),
        ("2024-07-05", 205.50, 208.00, 204.00, 206.75, 1300),
        ("2024-07-08", 207.25, 210.00, 205.00, 209.00, 1100),
        ("2024-07-09", 210.00, 212.00, 208.50, 211.50, 1000),
    ]
    holiday_orders = [
        ("2024-07-09", "sell", 100),
        ("2024-07-09", "buy", 50),
        ("2024-07-08", "buy", 12),
        ("2024-07-03", "sell", 40),
        ("2024-07-03", "buy", 5),
        ("2024-07-05", "buy", 7),
    ]

    tie_bars = [
        ("2024-04-01", 100.00, 105.00, 99.00, 104.00, 500),
        ("2024-04-02", 102.00, 106.00, 100.00, 101.00, 500),
        ("2024-04-03", 99.50, 103.00, 98.00, 102.50, 500),
    ]
    tie_orders = [
        ("2024-04-02", "sell", 20),
        ("2024-04-01", "sell", 50),
        ("2024-04-01", "buy", 10),
        ("2024-04-02", "buy", 5),
        ("2024-04-01", "sell", 50),
        ("2024-04-01", "buy", 3),
    ]

    rand_bars = make_random_bars(rng, 120, datetime.date(2024, 1, 1))
    dates = [b[0] for b in rand_bars]
    rand_orders = []
    # Guarantee orders on first, second-to-last, and last bars, plus random ties.
    rand_orders.append((dates[0], "sell", rng.randint(1, 100)))
    rand_orders.append((dates[0], "buy", rng.randint(1, 100)))
    rand_orders.append((dates[-2], "sell", rng.randint(1, 100)))
    rand_orders.append((dates[-1], "buy", rng.randint(1, 100)))
    rand_orders.append((dates[-1], "sell", rng.randint(1, 100)))
    hot_dates = rng.sample(dates[:-1], 8)
    for _ in range(95):
        d = rng.choice(hot_dates) if rng.random() < 0.4 else rng.choice(dates)
        rand_orders.append((d, rng.choice(["buy", "sell"]), rng.randint(1, 500)))
    rng.shuffle(rand_orders)

    cases = [
        ("the worked example with a weekend gap, tie, and last-bar order", worked_bars, worked_orders),
        ("an empty ORDERS file (should print nothing)", worked_bars, []),
        ("a single-bar BARS file where every order is on the last bar", single_bar, single_bar_orders),
        ("a holiday gap, first-bar and second-to-last orders, and multiple last-bar orders", holiday_bars, holiday_orders),
        ("same-date ties mixing sell/buy, quantities, and repeated orders", tie_bars, tie_orders),
        ("120 bars with multi-day gaps and 100 shuffled orders", rand_bars, rand_orders),
    ]
    for index, (label, bars, orders) in enumerate(cases):
        check(ctx, index, label, bars, orders)
