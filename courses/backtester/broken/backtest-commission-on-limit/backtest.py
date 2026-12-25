"""Broken stage 7: charges commission on the order target price instead of the fill price."""
import math
import sys

from orders import load_full_bars, load_orders_by_date, trigger_price


def _clean_zero(value):
    return 0.0 if abs(value) < 1e-12 else value


def simulate_backtest(bars_path, orders_path, starting_cash, commission_bps):
    cash = float(starting_cash)
    comm_bps = float(commission_bps)
    if not math.isfinite(cash) or not math.isfinite(comm_bps):
        raise ValueError("cash and commission must be finite numbers")
    if comm_bps < 0.0:
        raise ValueError("commission must be >= 0")

    comm_rate = comm_bps / 10000.0
    bars = load_full_bars(bars_path)
    if not bars:
        raise ValueError("bars CSV is empty")
    valid_dates = {bar[0] for bar in bars}
    orders_by_date = load_orders_by_date(orders_path, valid_dates)

    position = 0
    active = []
    fills = []
    for date_s, open_p, high_p, low_p, _close_p, _volume in bars:
        next_active = []
        for order in active:
            fill_price = trigger_price(order, open_p, high_p, low_p)
            if fill_price is None:
                next_active.append(order)
                continue
            qty = order["remaining"]
            comm_price = order["price"] if order["price"] is not None else fill_price  # Bug: ignores gap fill price
            commission = qty * comm_price * comm_rate
            if order["side"] == "buy":
                position += qty
                cash -= qty * fill_price + commission
            else:
                position -= qty
                cash += qty * fill_price - commission
            fills.append((date_s, order["side"], qty, fill_price, commission))
        active = next_active
        active.extend(orders_by_date.get(date_s, ()))

    last_close = bars[-1][4]
    final_equity = cash + position * last_close
    return fills, cash, final_equity


def run_backtest(args):
    if len(args) != 4:
        raise ValueError("usage: backtest BARS ORDERS CASH COMMISSION")
    fills, final_cash, final_equity = simulate_backtest(args[0], args[1], args[2], args[3])
    for fill_date, side, qty, fill_price, commission in fills:
        sys.stdout.write(
            f"{fill_date} {side} {qty} {_clean_zero(fill_price):.2f} {_clean_zero(commission):.2f}\n"
        )
    sys.stdout.write(f"final_cash {_clean_zero(final_cash):.2f}\n")
    sys.stdout.write(f"final_equity {_clean_zero(final_equity):.2f}\n")
