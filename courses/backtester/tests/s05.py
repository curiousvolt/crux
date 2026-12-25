"""Stage 5: costs. `costs BARS ORDERS CASH COMMISSION SPREAD SLIPPAGE` models trading friction."""
import datetime
import re

from crux_test import Fail

HEADER = "date,open,high,low,close,volume"
FILL_RE = re.compile(r"\d{4}-\d{2}-\d{2} (buy|sell) [1-9]\d* \d+\.\d{4} \d+\.\d{2}")
CASH_RE = re.compile(r"final_cash (-?\d+\.\d{2})")
EQ_RE = re.compile(r"final_equity (-?\d+\.\d{2})")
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


def expected_result(bars, orders, starting_cash, comm_bps, spread_bps, slip_bps):
    sorted_bars = sorted(bars, key=lambda b: b[0])
    index_by_date = {b[0]: i for i, b in enumerate(sorted_bars)}
    raw_fills = []
    for order_idx, (date_s, side, qty) in enumerate(orders):
        bar_idx = index_by_date[date_s]
        if bar_idx + 1 >= len(sorted_bars):
            continue
        next_bar = sorted_bars[bar_idx + 1]
        raw_fills.append((next_bar[0], order_idx, side, qty, next_bar[1]))
    raw_fills.sort(key=lambda item: (item[0], item[1]))

    impact = (spread_bps / 2.0 + slip_bps) / 10000.0
    comm_rate = comm_bps / 10000.0
    cash = float(starting_cash)
    position = 0
    executed = []
    for fill_date, _, side, qty, open_p in raw_fills:
        if side == "buy":
            fill_price = open_p * (1.0 + impact)
            commission = qty * fill_price * comm_rate
            position += qty
            cash -= qty * fill_price + commission
        else:
            fill_price = open_p * (1.0 - impact)
            commission = qty * fill_price * comm_rate
            position -= qty
            cash += qty * fill_price - commission
        executed.append((fill_date, side, qty, fill_price, commission, open_p))
    final_equity = cash + position * sorted_bars[-1][4]
    return executed, cash, final_equity


def format_expected(executed, final_cash, final_equity):
    lines = [f"{d} {side} {qty} {price:.4f} {comm:.2f}" for d, side, qty, price, comm, _ in executed]
    lines.append(f"final_cash {final_cash:.2f}")
    lines.append(f"final_equity {final_equity:.2f}")
    return lines


def fmt_num(value):
    return f"{value:g}" if value == int(value) else str(value)


def check(ctx, index, label, bars, orders, starting_cash, comm_bps, spread_bps, slip_bps):
    bars_path = ctx.write(f"bars_{index}.csv", format_bars_csv(bars).encode("utf-8"))
    orders_text = "\n".join(f"{d} {side} {qty}" for d, side, qty in orders)
    if orders_text:
        orders_text += "\n"
    orders_path = ctx.write(f"orders_{index}.txt", orders_text.encode("utf-8"))
    cash_s = f"{starting_cash:.2f}"
    comm_s = fmt_num(comm_bps)
    spread_s = fmt_num(spread_bps)
    slip_s = fmt_num(slip_bps)
    ran = f"costs {bars_path.name} {orders_path.name} {cash_s} {comm_s} {spread_s} {slip_s}"
    res = ctx.run("costs", bars_path, orders_path, cash_s, comm_s, spread_s, slip_s, about=label)
    lines = res.lines()

    want_fills, want_cash, want_eq = expected_result(
        bars, orders, starting_cash, comm_bps, spread_bps, slip_bps
    )
    want_lines = format_expected(want_fills, want_cash, want_eq)

    if len(lines) < 2:
        raise Fail(
            f"`{ran}` printed too few lines for {label} (expected fills followed by final_cash and final_equity).",
            cut_lines(want_lines),
            cut_lines(lines),
        )

    got_fill_lines = lines[:-2]
    got_cash_match = CASH_RE.fullmatch(lines[-2])
    got_eq_match = EQ_RE.fullmatch(lines[-1])
    if not got_cash_match or not got_eq_match:
        raise Fail(
            f"`{ran}` must end with `final_cash X` and `final_equity X` (2 decimals) for {label}.",
            cut_lines(want_lines),
            cut_lines(lines),
        )

    for line_no, line in enumerate(got_fill_lines, 1):
        if not FILL_RE.fullmatch(line):
            raise Fail(
                f"`{ran}` printed a fill line in the wrong format for {label} "
                f"(line {line_no}: {line[:80]!r}).",
                "date side quantity price commission (price 4 decimals, commission 2 decimals)",
                cut_lines(lines),
            )

    if len(got_fill_lines) != len(want_fills):
        raise Fail(
            f"`{ran}` printed {len(got_fill_lines)} fills for {label}, expected {len(want_fills)}.",
            cut_lines(want_lines),
            cut_lines(lines),
        )

    for line_no, (line, (want_d, want_side, want_qty, want_price, want_comm, open_p)) in enumerate(
        zip(got_fill_lines, want_fills), 1
    ):
        got_d, got_side, got_qty_s, got_price_s, got_comm_s = line.split()
        got_qty = int(got_qty_s)
        got_price = float(got_price_s)
        got_comm = float(got_comm_s)
        if (got_d, got_side, got_qty) != (want_d, want_side, want_qty):
            raise Fail(
                f"`{ran}` printed the wrong fill on line {line_no} for {label}. "
                "Keep fills sorted by fill_date, then ORDERS file order.",
                cut_lines(want_lines),
                cut_lines(lines),
            )
        if abs(got_price - want_price) > TOL + 1e-9:
            hint = ""
            full_spread_impact = (spread_bps + slip_bps) / 10000.0
            full_spread_price = open_p * (1.0 + full_spread_impact if want_side == "buy" else 1.0 - full_spread_impact)
            wrong_sell_price = open_p * (1.0 + (spread_bps / 2.0 + slip_bps) / 10000.0)
            if spread_bps > 0 and abs(got_price - full_spread_price) <= TOL + 1e-9:
                hint = " It looks like you applied the full SPREAD instead of SPREAD / 2."
            elif want_side == "sell" and (spread_bps > 0 or slip_bps > 0) and abs(got_price - wrong_sell_price) <= TOL + 1e-9:
                hint = " Spread and slippage must LOWER the fill price on a sell."
            raise Fail(
                f"`{ran}` printed fill price {got_price:.4f} on line {line_no} for {label}, "
                f"expected {want_price:.4f}.{hint}",
                cut_lines(want_lines),
                cut_lines(lines),
            )
        if abs(got_comm - want_comm) > TOL + 1e-9:
            hint = ""
            open_comm = want_qty * open_p * (comm_bps / 10000.0)
            if (spread_bps > 0 or slip_bps > 0) and abs(got_comm - open_comm) <= TOL + 1e-9:
                hint = " Compute commission using the fill price (after spread and slippage), not the raw open."
            raise Fail(
                f"`{ran}` printed commission {got_comm:.2f} on line {line_no} for {label}, "
                f"expected {want_comm:.2f}.{hint}",
                cut_lines(want_lines),
                cut_lines(lines),
            )

    got_cash = float(got_cash_match.group(1))
    got_eq = float(got_eq_match.group(1))
    if abs(got_cash - want_cash) > TOL + 1e-9:
        raise Fail(
            f"`{ran}` printed final_cash {got_cash:.2f} for {label}, expected {want_cash:.2f}.",
            cut_lines(want_lines),
            cut_lines(lines),
        )
    if abs(got_eq - want_eq) > TOL + 1e-9:
        raise Fail(
            f"`{ran}` printed final_equity {got_eq:.2f} for {label}, expected {want_eq:.2f}.",
            cut_lines(want_lines),
            cut_lines(lines),
        )


def make_random_bars(rng, count, start_date):
    bars = []
    current = start_date
    price_c = rng.randint(5000, 25000)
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
        ("2024-01-02", 100.00, 103.00, 99.00, 101.00, 1000),
        ("2024-01-03", 100.00, 104.00, 98.00, 102.00, 1000),
        ("2024-01-04", 110.00, 112.00, 108.00, 109.00, 1000),
    ]
    worked_orders = [
        ("2024-01-02", "buy", 20),
        ("2024-01-03", "sell", 10),
    ]

    high_cost_bars = [
        ("2024-05-01", 195.00, 202.00, 194.00, 200.00, 5000),
        ("2024-05-02", 200.00, 208.00, 198.00, 205.00, 5000),
        ("2024-05-03", 210.00, 215.00, 205.00, 212.00, 5000),
        ("2024-05-06", 220.00, 224.00, 216.00, 218.00, 5000),
    ]
    high_cost_orders = [
        ("2024-05-01", "buy", 1000),
        ("2024-05-02", "sell", 1500),
        ("2024-05-03", "buy", 200),
        ("2024-05-06", "sell", 50),
    ]

    tie_bars = [
        ("2024-04-01", 120.00, 125.00, 118.00, 122.00, 1000),
        ("2024-04-02", 125.00, 130.00, 123.00, 128.00, 1000),
        ("2024-04-05", 130.00, 134.00, 127.00, 129.00, 1000),
    ]
    tie_orders = [
        ("2024-04-02", "sell", 300),
        ("2024-04-01", "sell", 150),
        ("2024-04-01", "buy", 100),
        ("2024-04-02", "buy", 50),
    ]

    rand_bars = make_random_bars(rng, 60, datetime.date(2024, 1, 1))
    dates = [b[0] for b in rand_bars]
    rand_orders = [
        (dates[0], "buy", rng.randint(50, 200)),
        (dates[-2], "sell", rng.randint(50, 200)),
        (dates[-1], "buy", rng.randint(10, 50)),
    ]
    for _ in range(77):
        rand_orders.append((rng.choice(dates), rng.choice(["buy", "sell"]), rng.randint(10, 400)))
    rng.shuffle(rand_orders)

    cases = [
        ("the worked example (10 bps commission, 4 bps spread, 3 bps slippage)", worked_bars, worked_orders, 10000.00, 10, 4, 3),
        ("an empty ORDERS file (no fills, final cash and equity unchanged)", worked_bars, [], 10000.00, 15, 6, 4),
        ("zero commission, spread, and slippage", high_cost_bars, high_cost_orders, 50000.00, 0, 0, 0),
        ("commission only (spread and slippage are 0)", high_cost_bars, high_cost_orders, 50000.00, 25, 0, 0),
        ("spread only (commission and slippage are 0)", high_cost_bars, high_cost_orders, 50000.00, 0, 40, 0),
        ("slippage only (commission and spread are 0)", high_cost_bars, high_cost_orders, 50000.00, 0, 0, 30),
        ("high costs on large trades (catches full-spread, sell sign, and raw-open commission)", high_cost_bars, high_cost_orders, 50000.00, 50, 40, 30),
        ("fractional bps, weekend gap, and same-date sell-before-buy ties", tie_bars, tie_orders, 25000.00, 2.5, 1.5, 0.75),
        ("60 bars and 80 shuffled orders with fractional bps costs", rand_bars, rand_orders, 100000.00, 7.5, 5.25, 3.5),
    ]
    for index, (label, bars, orders, cash, comm, spread, slip) in enumerate(cases):
        check(ctx, index, label, bars, orders, cash, comm, spread, slip)
