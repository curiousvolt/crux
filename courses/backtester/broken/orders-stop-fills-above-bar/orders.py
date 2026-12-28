"""Stage 6: execute market, limit, and stop orders with a per-bar volume cap."""
import csv
import math
import sys
from collections import defaultdict


def load_full_bars(path):
    """Return sorted list of (date, open, high, low, close, volume) from a clean stage-1 CSV."""
    bars = []
    with open(path, "r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            if row and row.get("date"):
                bars.append(
                    (
                        row["date"].strip(),
                        float(row["open"]),
                        float(row["high"]),
                        float(row["low"]),
                        float(row["close"]),
                        int(row["volume"]),
                    )
                )
    bars.sort(key=lambda item: item[0])
    return bars


def load_orders_by_date(path, valid_dates):
    """Return dict mapping decision_date -> list of order dicts in file line order."""
    orders_by_date = defaultdict(list)
    with open(path, "r", encoding="utf-8") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line:
                continue
            parts = line.split()
            if len(parts) < 4:
                raise ValueError(f"invalid order line: {line!r}")
            date_s, side, qty_s, order_type = parts[0], parts[1], parts[2], parts[3]
            if date_s not in valid_dates:
                raise ValueError(f"order date not found in bars: {date_s}")
            if side not in ("buy", "sell"):
                raise ValueError(f"unknown side: {side}")
            qty = int(qty_s)
            if qty <= 0:
                raise ValueError(f"quantity must be positive: {qty}")
            if order_type == "market":
                if len(parts) != 4:
                    raise ValueError(f"market order takes no price: {line!r}")
                price = None
            elif order_type in ("limit", "stop"):
                if len(parts) != 5:
                    raise ValueError(f"{order_type} order requires a price: {line!r}")
                price = float(parts[4])
                if not math.isfinite(price) or price <= 0.0:
                    raise ValueError(f"invalid order price: {parts[4]!r}")
            else:
                raise ValueError(f"unknown order type: {order_type}")
            orders_by_date[date_s].append(
                {"side": side, "type": order_type, "price": price, "remaining": qty}
            )
    return orders_by_date


def trigger_price(order, open_p, high_p, low_p):
    """Return the fill price if the order triggers on this bar, else None."""
    order_type = order["type"]
    side = order["side"]
    limit = order["price"]
    if order_type == "market":
        return open_p
    if order_type == "limit":
        if side == "buy":
            if open_p <= limit:
                return open_p
            if low_p <= limit:
                return limit
            return None
        if open_p >= limit:
            return open_p
        if high_p >= limit:
            return limit
        return None
    if order_type == "stop":
        if side == "buy":
            if open_p >= limit:
                return open_p
            if high_p >= limit:
                return high_p + 0.5  # bug: fills above the bar's high
            return None
        if open_p <= limit:
            return open_p
        if low_p <= limit:
            return limit
        return None
    raise ValueError(f"unknown order type: {order_type}")


def simulate_orders(bars_path, orders_path, percent):
    """Return list of (fill_date, side, quantity, fill_price) in date then priority order."""
    pct = int(percent)
    if pct < 1 or pct > 100:
        raise ValueError("percent must be an integer from 1 to 100")

    bars = load_full_bars(bars_path)
    valid_dates = {bar[0] for bar in bars}
    orders_by_date = load_orders_by_date(orders_path, valid_dates)

    active = []
    fills = []
    for date_s, open_p, high_p, low_p, _close_p, volume in bars:
        remaining_cap = (volume * pct) // 100
        next_active = []
        for order in active:
            fill_price = trigger_price(order, open_p, high_p, low_p)
            if fill_price is not None and remaining_cap > 0:
                fill_qty = min(order["remaining"], remaining_cap)
                remaining_cap -= fill_qty
                order["remaining"] -= fill_qty
                fills.append((date_s, order["side"], fill_qty, fill_price))
            if order["remaining"] > 0:
                next_active.append(order)
        active = next_active
        active.extend(orders_by_date.get(date_s, ()))
    return fills


def run_orders(args):
    if len(args) != 3:
        raise ValueError("usage: orders BARS ORDERS PERCENT")
    for fill_date, side, qty, fill_price in simulate_orders(args[0], args[1], args[2]):
        sys.stdout.write(f"{fill_date} {side} {qty} {fill_price:.2f}\n")
