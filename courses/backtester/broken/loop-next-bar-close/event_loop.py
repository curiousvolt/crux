"""BROKEN: fills orders at the next bar's close instead of the next bar's open."""
import csv
import sys


def load_bar_closes(path):
    bars = []
    with open(path, "r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            if row and row.get("date"):
                bars.append((row["date"].strip(), float(row["close"])))
    bars.sort(key=lambda item: item[0])
    return bars


def simulate_fills(bars_path, orders_path):
    bars = load_bar_closes(bars_path)
    index_by_date = {date_s: i for i, (date_s, _) in enumerate(bars)}

    fills = []
    with open(orders_path, "r", encoding="utf-8") as handle:
        for order_idx, raw_line in enumerate(handle):
            line = raw_line.strip()
            if not line:
                continue
            date_s, side, qty_s = line.split()
            bar_idx = index_by_date[date_s]
            if bar_idx + 1 >= len(bars):
                continue
            fill_date, fill_price = bars[bar_idx + 1]
            fills.append((fill_date, order_idx, side, int(qty_s), fill_price))

    fills.sort(key=lambda item: (item[0], item[1]))
    return [(fill_date, side, qty, fill_price) for fill_date, _, side, qty, fill_price in fills]


def run_event_loop(args):
    for fill_date, side, qty, fill_price in simulate_fills(args[0], args[1]):
        sys.stdout.write(f"{fill_date} {side} {qty} {fill_price:.2f}\n")
