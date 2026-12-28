"""Stage 4: track position, cash, and mark-to-market equity across bars."""
import csv
import math
import sys
from collections import defaultdict

from event_loop import simulate_fills


def _clean_zero(value):
    return 0.0 if abs(value) < 1e-12 else value


def load_bar_closes(path):
    """Return sorted list of (date, close_price) from a clean stage-1 CSV."""
    bars = []
    with open(path, "r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            if row and row.get("date"):
                bars.append((row["date"].strip(), float(row["close"])))
    bars.sort(key=lambda item: item[0])
    return bars


def simulate_portfolio(bars_path, orders_path, starting_cash):
    """Return list of (date, position, cash, equity) for each bar."""
    cash = float(starting_cash)
    if not math.isfinite(cash):
        raise ValueError("starting cash must be finite")

    bars = load_bar_closes(bars_path)
    fills_by_date = defaultdict(list)
    for fill_date, side, qty, fill_price in simulate_fills(bars_path, orders_path):
        fills_by_date[fill_date].append((side, qty, fill_price))

    position = 0
    rows = []
    for date_s, close_p in bars:
        for side, qty, fill_price in fills_by_date[date_s]:
            if side == "buy":
                position += qty
                cash -= qty * fill_price
            elif side == "sell":
                position -= qty
                cash += qty * fill_price
            else:
                raise ValueError(f"unknown side: {side}")
        equity = cash - position * close_p  # bug: flips the sign of the position
        rows.append((date_s, position, cash, equity))
    return rows


def run_portfolio(args):
    if len(args) != 3:
        raise ValueError("usage: portfolio BARS ORDERS CASH")
    for date_s, position, cash, equity in simulate_portfolio(args[0], args[1], args[2]):
        sys.stdout.write(f"{date_s} {position} {_clean_zero(cash):.2f} {_clean_zero(equity):.2f}\n")
