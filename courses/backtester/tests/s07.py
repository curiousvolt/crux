"""Stage 7: cross-check. `backtest BARS ORDERS CASH COMMISSION` compared directly against backtrader."""
import datetime
import importlib.util
import re
import sys
import types
from collections import defaultdict
from pathlib import Path


def _load_kit():
    name = "backtester_kit"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parent / "kit.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


kit = _load_kit()
# backtrader looks up sys.modules[cls.__module__]; the runner loads stage files without registering them.
sys.modules.setdefault(__name__, types.ModuleType(__name__))
from crux_test import Fail  # noqa: E402

HEADER = "date,open,high,low,close,volume"
FILL_RE = re.compile(r"\d{4}-\d{2}-\d{2} (buy|sell) [1-9]\d* \d+\.\d{2} \d+\.\d{2}")
CASH_RE = re.compile(r"final_cash (-?\d+\.\d{2})")
EQ_RE = re.compile(r"final_equity (-?\d+\.\d{2})")
TOL = 0.01
LARGE_CASH = 1000000000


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


def fmt_num(value):
    return f"{value:g}" if value == int(value) else str(value)


def run_backtrader(bt, bars, orders, starting_cash, comm_bps):
    """Run the same bars and orders through backtrader and return (fills, final_cash, final_equity)."""
    sorted_bars = sorted(bars, key=lambda b: b[0])
    orders_by_date = defaultdict(list)
    for order in orders:
        orders_by_date[order[0]].append(order)

    class ListData(bt.feed.DataBase):
        params = (("bars", ()),)

        def start(self):
            super().start()
            self._idx = 0

        def _load(self):
            if self._idx >= len(self.p.bars):
                return False
            date_s, open_p, high_p, low_p, close_p, vol = self.p.bars[self._idx]
            self._idx += 1
            dt = datetime.datetime.strptime(date_s, "%Y-%m-%d")
            self.lines.datetime[0] = bt.date2num(dt)
            self.lines.open[0] = float(open_p)
            self.lines.high[0] = float(high_p)
            self.lines.low[0] = float(low_p)
            self.lines.close[0] = float(close_p)
            self.lines.volume[0] = float(vol)
            self.lines.openinterest[0] = 0.0
            return True

    exec_types = {
        "market": bt.Order.Market,
        "limit": bt.Order.Limit,
        "stop": bt.Order.Stop,
    }
    recorded = []

    class ReplayStrategy(bt.Strategy):
        def next(self):
            date_s = self.datas[0].datetime.date(0).isoformat()
            for order in orders_by_date.get(date_s, ()):
                side, qty, order_type = order[1], order[2], order[3]
                kwargs = {"size": qty, "exectype": exec_types[order_type], "valid": None}
                if order_type != "market":
                    kwargs["price"] = float(order[4])
                if side == "buy":
                    self.buy(**kwargs)
                else:
                    self.sell(**kwargs)

        def notify_order(self, order):
            if order.status == order.Completed:
                fill_date = bt.num2date(order.executed.dt).date().isoformat()
                side = "buy" if order.isbuy() else "sell"
                qty = int(abs(round(order.executed.size)))
                recorded.append(
                    (fill_date, order.ref, side, qty, float(order.executed.price), float(order.executed.comm))
                )

    cerebro = bt.Cerebro(stdstats=False)
    cerebro.broker.setcash(float(starting_cash))
    cerebro.broker.set_checksubmit(False)
    cerebro.broker.setcommission(commission=comm_bps / 10000.0)
    cerebro.adddata(ListData(bars=sorted_bars))
    cerebro.addstrategy(ReplayStrategy)
    cerebro.run()

    recorded.sort(key=lambda item: (item[0], item[1]))
    fills = [(d, side, qty, price, comm) for d, _, side, qty, price, comm in recorded]
    return fills, float(cerebro.broker.getcash()), float(cerebro.broker.getvalue())


def format_expected(fills, final_cash, final_equity):
    lines = [f"{d} {side} {qty} {price:.2f} {comm:.2f}" for d, side, qty, price, comm in fills]
    lines.append(f"final_cash {final_cash:.2f}")
    lines.append(f"final_equity {final_equity:.2f}")
    return lines


def check(ctx, bt, index, label, bars, orders, starting_cash, comm_bps):
    bars_path = ctx.write(f"bars_{index}.csv", format_bars_csv(bars).encode("utf-8"))
    orders_path = ctx.write(f"orders_{index}.txt", format_orders(orders).encode("utf-8"))
    cash_s = str(starting_cash)
    comm_s = fmt_num(comm_bps)
    ran = f"backtest {bars_path.name} {orders_path.name} {cash_s} {comm_s}"
    res = ctx.run("backtest", bars_path, orders_path, cash_s, comm_s, about=label)
    lines = res.lines()

    want_fills, want_cash, want_eq = run_backtrader(bt, bars, orders, starting_cash, comm_bps)
    want_lines = format_expected(want_fills, want_cash, want_eq)

    if len(lines) < 2:
        raise Fail(
            f"`{ran}` printed too few lines for {label} "
            "(expected fills followed by final_cash and final_equity).",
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
                "date side quantity price commission (price and commission 2 decimals)",
                cut_lines(lines),
            )

    if len(got_fill_lines) != len(want_fills):
        raise Fail(
            f"`{ran}` printed {len(got_fill_lines)} fills for {label}, backtrader produced {len(want_fills)}.",
            cut_lines(want_lines),
            cut_lines(lines),
        )

    for line_no, (line, (want_d, want_side, want_qty, want_price, want_comm)) in enumerate(
        zip(got_fill_lines, want_fills), 1
    ):
        got_d, got_side, got_qty_s, got_price_s, got_comm_s = line.split()
        got_qty = int(got_qty_s)
        got_price = float(got_price_s)
        got_comm = float(got_comm_s)
        if (got_d, got_side, got_qty) != (want_d, want_side, want_qty):
            raise Fail(
                f"`{ran}` differs from backtrader on fill {line_no} for {label}. "
                "Check order eligibility (next bar only), trigger rules, and (decision date, file line) priority.",
                cut_lines(want_lines),
                cut_lines(lines),
            )
        if abs(got_price - want_price) > TOL + 1e-9:
            raise Fail(
                f"`{ran}` printed fill price {got_price:.2f} on line {line_no} for {label}, "
                f"backtrader filled at {want_price:.2f}.",
                cut_lines(want_lines),
                cut_lines(lines),
            )
        if abs(got_comm - want_comm) > TOL + 1e-9:
            raise Fail(
                f"`{ran}` printed commission {got_comm:.2f} on line {line_no} for {label}, "
                f"backtrader charged {want_comm:.2f}. Commission must be computed from fill price, not order target price.",
                cut_lines(want_lines),
                cut_lines(lines),
            )

    got_cash = float(got_cash_match.group(1))
    got_eq = float(got_eq_match.group(1))
    if abs(got_cash - want_cash) > TOL + 1e-9:
        raise Fail(
            f"`{ran}` printed final_cash {got_cash:.2f} for {label}, backtrader reported {want_cash:.2f}.",
            cut_lines(want_lines),
            cut_lines(lines),
        )
    if abs(got_eq - want_eq) > TOL + 1e-9:
        raise Fail(
            f"`{ran}` printed final_equity {got_eq:.2f} for {label}, backtrader reported {want_eq:.2f}.",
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
        vol = rng.randint(100, 50000)
        bars.append((current.isoformat(), open_c / 100.0, high_c / 100.0, low_c / 100.0, close_c / 100.0, vol))
        price_c = close_c
    return bars


def run(ctx):
    bt = kit.load_backtrader()
    rng = ctx.rng

    worked_bars = [
        ("2024-01-02", 100.00, 103.00, 99.00, 101.00, 1000),
        ("2024-01-03", 95.00, 99.00, 94.00, 98.00, 1000),
        ("2024-01-04", 104.00, 106.00, 102.00, 103.00, 1000),
        ("2024-01-05", 100.00, 102.00, 96.00, 99.00, 1000),
    ]
    worked_orders = [
        ("2024-01-02", "buy", 50, "market"),
        ("2024-01-02", "buy", 100, "limit", 98.00),
        ("2024-01-02", "sell", 60, "stop", 97.00),
        ("2024-01-03", "buy", 40, "stop", 102.00),
        ("2024-01-05", "sell", 20, "market"),
    ]

    single_bar = [("2024-02-01", 100.00, 105.00, 95.00, 102.00, 1000)]
    single_bar_orders = [
        ("2024-02-01", "buy", 10, "market"),
        ("2024-02-01", "buy", 10, "limit", 105.00),
        ("2024-02-01", "sell", 10, "stop", 105.00),
    ]

    triggers_bars = [
        ("2024-03-01", 100.00, 102.00, 98.00, 100.00, 1000),
        ("2024-03-04", 94.00, 99.00, 92.00, 96.00, 1000),
        ("2024-03-05", 108.00, 112.00, 106.00, 110.00, 1000),
        ("2024-03-06", 100.00, 105.00, 95.00, 102.00, 1000),
    ]
    triggers_orders = [
        ("2024-03-01", "buy", 100, "limit", 96.00),
        ("2024-03-01", "buy", 100, "limit", 94.00),
        ("2024-03-01", "sell", 100, "stop", 95.00),
        ("2024-03-01", "sell", 100, "stop", 94.00),
        ("2024-03-01", "sell", 100, "limit", 101.00),
        ("2024-03-01", "sell", 100, "limit", 108.00),
        ("2024-03-01", "buy", 100, "stop", 103.00),
        ("2024-03-01", "buy", 100, "stop", 108.00),
        ("2024-03-05", "buy", 50, "limit", 95.00),
        ("2024-03-05", "sell", 50, "limit", 105.00),
        ("2024-03-05", "buy", 50, "stop", 105.00),
        ("2024-03-05", "sell", 50, "stop", 95.00),
        ("2024-03-05", "buy", 50, "limit", 94.99),
        ("2024-03-05", "sell", 50, "limit", 105.01),
        ("2024-03-05", "buy", 50, "stop", 105.01),
        ("2024-03-05", "sell", 50, "stop", 94.99),
    ]

    # Unsorted bars, shuffled orders, cross-date priority, and long -> short -> long reversals.
    reversal_bars = [
        ("2024-04-04", 112.00, 118.00, 108.00, 115.00, 1000),
        ("2024-04-02", 102.00, 106.00, 99.00, 104.00, 1000),
        ("2024-04-01", 100.00, 103.00, 98.00, 101.00, 1000),
        ("2024-04-03", 108.00, 113.00, 105.00, 110.00, 1000),
        ("2024-04-05", 105.00, 109.00, 101.00, 103.00, 1000),
    ]
    reversal_orders = [
        ("2024-04-02", "sell", 200, "market"),
        ("2024-04-01", "buy", 80, "market"),
        ("2024-04-01", "buy", 100, "stop", 111.00),
        ("2024-04-03", "buy", 150, "limit", 106.00),
        ("2024-04-02", "sell", 50, "limit", 112.00),
        ("2024-04-05", "buy", 300, "market"),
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
        ("the worked example (market, gap limit, gap stop, last-bar order, 10 bps)", worked_bars, worked_orders, LARGE_CASH, 10),
        ("an empty ORDERS file (no fills, cash and equity unchanged)", worked_bars, [], LARGE_CASH, 10),
        ("a single-bar BARS file (orders never become eligible)", single_bar, single_bar_orders, LARGE_CASH, 15),
        ("all limit and stop trigger rules with 15 bps commission", triggers_bars, triggers_orders, LARGE_CASH, 15),
        ("zero commission across gap limits and stops", triggers_bars, triggers_orders, LARGE_CASH, 0),
        ("high commission (50 bps) with gap fills", triggers_bars, triggers_orders, LARGE_CASH, 50),
        ("unsorted bars, shuffled orders, cross-date priority, and position reversals (25 bps)", reversal_bars, reversal_orders, LARGE_CASH, 25),
        ("80 bars and 90 shuffled market/limit/stop orders with 12.5 bps commission", rand_bars, rand_orders, LARGE_CASH, 12.5),
    ]
    for index, (label, bars, orders, cash, comm) in enumerate(cases):
        check(ctx, bt, index, label, bars, orders, cash, comm)
