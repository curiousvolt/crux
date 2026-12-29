"""Stage 5: apply spread, slippage, and percentage commission to market fills."""
import csv
import math
import sys

from event_loop import simulate_fills


def _clean_zero(value):
    return 0.0 if abs(value) < 1e-12 else value


def load_last_close(path):
    """Return the close price of the latest bar in a clean stage-1 CSV."""
    bars = []
    with open(path, "r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            if row and row.get("date"):
                bars.append((row["date"].strip(), float(row["close"])))
    if not bars:
        raise ValueError("bars CSV is empty")
    bars.sort(key=lambda item: item[0])
    return bars[-1][1]


def simulate_costs(bars_path, orders_path, starting_cash, commission_bps, spread_bps, slippage_bps):
    """Return (fills, final_cash, final_equity). Each fill is (date, side, qty, price, commission)."""
    cash = float(starting_cash)
    comm_bps = float(commission_bps)
    spr_bps = float(spread_bps)
    slip_bps = float(slippage_bps)
    if not all(math.isfinite(v) for v in (cash, comm_bps, spr_bps, slip_bps)):
        raise ValueError("cash and cost parameters must be finite numbers")
    if comm_bps < 0.0 or spr_bps < 0.0 or slip_bps < 0.0:
        raise ValueError("commission, spread, and slippage must be >= 0")

    impact = (spr_bps / 2.0 + slip_bps) / 10000.0
    comm_rate = comm_bps / 10000.0
    last_close = load_last_close(bars_path)

    position = 0
    executed = []
    for fill_date, side, qty, open_p in simulate_fills(bars_path, orders_path):
        if side == "buy":
            fill_price = open_p * (1.0 + impact)
            commission = qty * fill_price * comm_rate
            position += qty
            cash -= qty * fill_price + commission
        elif side == "sell":
            fill_price = open_p * (1.0 - impact)
            commission = qty * fill_price * comm_rate
            position -= qty
            cash += qty * fill_price - commission
        else:
            raise ValueError(f"unknown side: {side}")
        executed.append((fill_date, side, qty, fill_price, commission))

    final_equity = cash + position * last_close
    return executed, cash, final_equity


def run_costs(args):
    if len(args) != 6:
        raise ValueError("usage: costs BARS ORDERS CASH COMMISSION SPREAD SLIPPAGE")
    executed, final_cash, final_equity = simulate_costs(
        args[0], args[1], args[2], args[3], args[4], args[5]
    )
    for fill_date, side, qty, fill_price, commission in executed:
        sys.stdout.write(
            f"{fill_date} {side} {qty} {_clean_zero(fill_price):.4f} {_clean_zero(commission):.2f}\n"
        )
    sys.stdout.write(f"final_cash {_clean_zero(final_cash):.2f}\n")
    sys.stdout.write(f"final_equity {_clean_zero(final_equity):.2f}\n")
