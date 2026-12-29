"""Stage 6: orders. `orders BARS ORDERS PERCENT` runs market, limit, and stop orders with a volume cap."""
import datetime
import re
from collections import defaultdict

from crux_test import Fail

HEADER = "date,open,high,low,close,volume"
LINE_RE = re.compile(r"\d{4}-\d{2}-\d{2} (buy|sell) [1-9]\d* \d+\.\d{2}")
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


def format_orders(orders):
    lines = []
    for order in orders:
        date_s, side, qty, order_type = order[0], order[1], order[2], order[3]
        if order_type == "market":
            lines.append(f"{date_s} {side} {qty} market")
        else:
            lines.append(f"{date_s} {side} {qty} {order_type} {order[4]:.2f}")
    return ("\n".join(lines) + "\n") if lines else ""


def match_price(order, open_p, high_p, low_p):
    side = order["side"]
    order_type = order["type"]
    target = order["price"]
    if order_type == "market":
        return open_p
    if order_type == "limit":
        if side == "buy":
            if open_p <= target:
                return open_p
            if low_p <= target:
                return target
            return None
        if open_p >= target:
            return open_p
        if high_p >= target:
            return target
        return None
    if side == "buy":
        if open_p >= target:
            return open_p
        if high_p >= target:
            return target
        return None
    if open_p <= target:
        return open_p
    if low_p <= target:
        return target
    return None


def expected_fills(bars, orders, percent):
    sorted_bars = sorted(bars, key=lambda b: b[0])
    orders_by_date = defaultdict(list)
    for order in orders:
        date_s, side, qty, order_type = order[0], order[1], order[2], order[3]
        price = None if order_type == "market" else float(order[4])
        orders_by_date[date_s].append({"side": side, "type": order_type, "price": price, "remaining": qty})

    active = []
    fills = []
    for date_s, open_p, high_p, low_p, _close_p, volume in sorted_bars:
        cap = (volume * percent) // 100
        next_active = []
        for order in active:
            price = match_price(order, open_p, high_p, low_p)
            if price is not None and cap > 0:
                fill_qty = min(order["remaining"], cap)
                cap -= fill_qty
                order["remaining"] -= fill_qty
                fills.append((date_s, order["side"], fill_qty, price))
            if order["remaining"] > 0:
                next_active.append(order)
        active = next_active
        active.extend(orders_by_date.get(date_s, ()))
    return fills


def format_fills(fills):
    return [f"{d} {side} {qty} {price:.2f}" for d, side, qty, price in fills]


def check(ctx, index, label, bars, orders, percent):
    bars_path = ctx.write(f"bars_{index}.csv", format_bars_csv(bars).encode("utf-8"))
    orders_path = ctx.write(f"orders_{index}.txt", format_orders(orders).encode("utf-8"))
    ran = f"orders {bars_path.name} {orders_path.name} {percent}"
    res = ctx.run("orders", bars_path, orders_path, str(percent), about=label)
    lines = res.lines()

    want = expected_fills(bars, orders, percent)
    want_lines = format_fills(want)

    for line_no, line in enumerate(lines, 1):
        if not LINE_RE.fullmatch(line):
            extra = " Never print a zero-quantity fill." if " 0 " in f" {line} " else ""
            raise Fail(
                f"`{ran}` printed a line in the wrong format for {label} "
                f"(line {line_no}: {line[:80]!r}).{extra}",
                "date side quantity price (positive integer quantity, price 2 decimals)",
                cut_lines(lines),
            )

    # Invariants, checked on the printed fills alone: on each bar the filled quantity stays within
    # that bar's volume cap, and every fill price lies inside the bar's high and low.
    bar_by_date = {b[0]: b for b in bars}
    cap_by_date = {b[0]: (b[5] * percent) // 100 for b in bars}
    filled_by_date = defaultdict(int)
    for line in lines:
        date_s, _side, qty_s, price_s = line.split()
        if date_s not in bar_by_date:
            continue  # an unknown date is reported by the exact check below
        filled_by_date[date_s] += int(qty_s)
        high_p, low_p = bar_by_date[date_s][2], bar_by_date[date_s][3]
        if not (low_p - 1e-9 <= float(price_s) <= high_p + 1e-9):
            raise Fail(
                f"`{ran}` filled at {price_s} on {date_s} for {label}, which is outside that bar's "
                f"range {low_p:.2f} to {high_p:.2f}.",
                "every fill price between the bar's low and high",
                cut_lines(lines),
            )
    for date_s, total in sorted(filled_by_date.items()):
        if total > cap_by_date[date_s]:
            raise Fail(
                f"`{ran}` filled {total} units on {date_s} for {label}, more than that bar's "
                f"volume allows at {percent}% ({cap_by_date[date_s]}).",
                f"at most {cap_by_date[date_s]} units filled on {date_s}",
                cut_lines(lines),
            )

    if len(lines) != len(want):
        raise Fail(
            f"`{ran}` printed {len(lines)} fills for {label}, expected {len(want)}.",
            cut_lines(want_lines),
            cut_lines(lines),
        )

    for line_no, (line, (want_d, want_side, want_qty, want_price)) in enumerate(zip(lines, want), 1):
        got_d, got_side, got_qty_s, got_price_s = line.split()
        got_qty = int(got_qty_s)
        got_price = float(got_price_s)
        if (got_d, got_side, got_qty) != (want_d, want_side, want_qty):
            raise Fail(
                f"`{ran}` printed the wrong fill on line {line_no} for {label}. "
                "Check order priority (decision date, file line), the shared bar volume cap, "
                "and that partial limit/stop orders must re-trigger on later bars.",
                cut_lines(want_lines),
                cut_lines(lines),
            )
        if abs(got_price - want_price) > TOL + 1e-9:
            raise Fail(
                f"`{ran}` printed price {got_price:.2f} on line {line_no} for {label}, "
                f"expected {want_price:.2f}.",
                cut_lines(want_lines),
                cut_lines(lines),
            )


def make_random_bars(rng, count, start_date):
    bars = []
    current = start_date
    price_c = rng.randint(5000, 18000)
    for _ in range(count):
        gap = rng.randint(1, 3)
        current += datetime.timedelta(days=gap)
        open_c = max(500, price_c + rng.randint(-400, 400))
        delta = rng.choice([d for d in range(-400, 401) if d != 0])
        close_c = max(500, open_c + delta)
        low_c = max(100, min(open_c, close_c) - rng.randint(10, 350))
        high_c = max(open_c, close_c) + rng.randint(10, 350)
        vol = rng.choice([0, rng.randint(10, 150), rng.randint(100, 500)])
        bars.append((current.isoformat(), open_c / 100.0, high_c / 100.0, low_c / 100.0, close_c / 100.0, vol))
        price_c = close_c
    return bars


def run(ctx):
    rng = ctx.rng

    worked_bars = [
        ("2024-01-02", 100.00, 102.00, 99.00, 101.00, 100),
        ("2024-01-03", 95.00, 98.00, 94.00, 97.00, 20),
        ("2024-01-04", 103.00, 105.00, 101.00, 104.00, 40),
        ("2024-01-05", 99.00, 101.00, 96.00, 97.00, 40),
    ]
    worked_orders = [
        ("2024-01-02", "buy", 6, "market"),
        ("2024-01-02", "buy", 10, "limit", 98.00),
        ("2024-01-02", "sell", 5, "stop", 97.50),
    ]

    single_bar = [("2024-02-01", 100.00, 105.00, 95.00, 102.00, 1000)]
    single_bar_orders = [
        ("2024-02-01", "buy", 10, "market"),
        ("2024-02-01", "buy", 10, "limit", 105.00),
        ("2024-02-01", "sell", 10, "stop", 105.00),
    ]

    # All 4 conditional order types across gap-through, exact open touch, intraday touch, and miss.
    triggers_bars = [
        ("2024-03-01", 100.00, 102.00, 98.00, 100.00, 1000),
        ("2024-03-04", 94.00, 99.00, 92.00, 96.00, 1000),  # gap down open=94, high=99, low=92
        ("2024-03-05", 108.00, 112.00, 106.00, 110.00, 1000),  # gap up open=108, high=112, low=106
        ("2024-03-06", 100.00, 105.00, 95.00, 102.00, 1000),  # wide intraday range
    ]
    triggers_orders = [
        ("2024-03-01", "buy", 10, "limit", 96.00),   # fills 2024-03-04 at open 94.00 (gap down)
        ("2024-03-01", "buy", 10, "limit", 94.00),   # fills 2024-03-04 at open 94.00 (exact open)
        ("2024-03-01", "sell", 10, "stop", 95.00),   # fills 2024-03-04 at open 94.00 (gap down)
        ("2024-03-01", "sell", 10, "stop", 94.00),   # fills 2024-03-04 at open 94.00 (exact open)
        ("2024-03-01", "sell", 10, "limit", 101.00), # misses 03-04, fills 03-05 at open 108.00 (gap up)
        ("2024-03-01", "sell", 10, "limit", 108.00), # misses 03-04, fills 03-05 at open 108.00 (exact open)
        ("2024-03-01", "buy", 10, "stop", 103.00),   # misses 03-04, fills 03-05 at open 108.00 (gap up)
        ("2024-03-01", "buy", 10, "stop", 108.00),   # misses 03-04, fills 03-05 at open 108.00 (exact open)
        ("2024-03-05", "buy", 10, "limit", 95.00),   # intraday exact low touch -> 95.00 on 03-06
        ("2024-03-05", "sell", 10, "limit", 105.00), # intraday exact high touch -> 105.00 on 03-06
        ("2024-03-05", "buy", 10, "stop", 105.00),   # intraday exact high touch -> 105.00 on 03-06
        ("2024-03-05", "sell", 10, "stop", 95.00),   # intraday exact low touch -> 95.00 on 03-06
        ("2024-03-05", "buy", 10, "limit", 94.99),   # never reached
        ("2024-03-05", "sell", 10, "limit", 105.01), # never reached
        ("2024-03-05", "buy", 10, "stop", 105.01),   # never reached
        ("2024-03-05", "sell", 10, "stop", 94.99),   # never reached
    ]

    # Priority: earlier decision date beats later line number; non-triggering higher-priority order yields cap;
    # zero-volume bar emits nothing; partially filled stop must re-trigger on a later bar.
    priority_bars = [
        ("2024-04-04", 100.00, 108.00, 96.00, 106.00, 100),  # cap 20 at 20%: triggers buy stop 105 (partial)
        ("2024-04-02", 100.00, 103.00, 99.00, 101.00, 0),    # zero volume: nothing fills
        ("2024-04-01", 100.00, 102.00, 98.00, 100.00, 50),
        ("2024-04-03", 100.00, 104.00, 97.00, 102.00, 50),   # cap 10: higher-prio limit misses, market fills 10
        ("2024-04-05", 100.00, 103.00, 98.00, 101.00, 100),  # cap 20: stop 105 misses (high 103), must NOT fill
        ("2024-04-08", 106.00, 109.00, 104.00, 107.00, 200), # cap 40: stop 105 gaps up -> open 106.00
    ]
    priority_orders = [
        ("2024-04-02", "buy", 15, "market"),         # decided 04-02 line 0: lower priority than 04-01 line 2
        ("2024-04-01", "buy", 30, "limit", 90.00),   # decided 04-01 line 1: misses until never
        ("2024-04-01", "buy", 25, "stop", 105.00),   # decided 04-01 line 2: beats 04-02 line 0 on 04-04
    ]

    # Exact integer floor test: 100 * 29 // 100 == 29, whereas int(100 * (29 / 100)) == 28.
    floor_bars = [
        ("2024-06-01", 50.00, 52.00, 49.00, 51.00, 100),
        ("2024-06-02", 52.00, 54.00, 50.00, 53.00, 100),
    ]
    floor_orders = [
        ("2024-06-01", "buy", 40, "market"),
    ]

    tiny_pct_bars = [
        ("2024-07-01", 80.00, 82.00, 79.00, 81.00, 50),
        ("2024-07-02", 81.00, 83.00, 80.00, 82.00, 50),   # floor(50 * 1 / 100) == 0 -> no fill
        ("2024-07-03", 82.00, 85.00, 81.00, 84.00, 150),  # floor(150 * 1 / 100) == 1 -> fill 1
    ]
    tiny_pct_orders = [
        ("2024-07-01", "sell", 5, "market"),
    ]

    rand_bars = make_random_bars(rng, 80, datetime.date(2024, 1, 1))
    dates = [b[0] for b in rand_bars]
    rand_orders = []
    for _ in range(90):
        idx = rng.randrange(len(rand_bars))
        ref_close = rand_bars[idx][4]
        order_type = rng.choice(["market", "limit", "stop"])
        side = rng.choice(["buy", "sell"])
        qty = rng.randint(5, 80)
        if order_type == "market":
            rand_orders.append((dates[idx], side, qty, "market"))
        else:
            offset = rng.randint(-600, 600) / 100.0
            target = max(1.00, round(ref_close + offset, 2))
            rand_orders.append((dates[idx], side, qty, order_type, target))
    rng.shuffle(rand_orders)

    cases = [
        ("a small example (market, gap limit, partial re-trigger, stop, cap)", worked_bars, worked_orders, 50),
        ("an empty ORDERS file (should print nothing)", worked_bars, [], 50),
        ("a single-bar BARS file (orders never become eligible)", single_bar, single_bar_orders, 100),
        ("all limit and stop trigger rules (gap, exact open, intraday touch, miss)", triggers_bars, triggers_orders, 100),
        ("unsorted bars, priority across dates, zero volume, and partial stop re-trigger", priority_bars, priority_orders, 20),
        ("integer floor volume cap (100 * 29 / 100 = 29, not float 28)", floor_bars, floor_orders, 29),
        ("PERCENT=1 with cap rounding down to 0 then 1 (no zero-qty fills)", tiny_pct_bars, tiny_pct_orders, 1),
        ("80 bars and 90 shuffled market/limit/stop orders at PERCENT=20", rand_bars, rand_orders, 20),
    ]
    for index, (label, bars, orders, percent) in enumerate(cases):
        check(ctx, index, label, bars, orders, percent)
