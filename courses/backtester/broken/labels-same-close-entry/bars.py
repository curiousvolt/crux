"""Stage 1: validate OHLCV bars CSV, keep the last valid row per date, print sorted."""
import csv
import datetime
import math
import re
import sys

DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
INT_RE = re.compile(r"\d+")


def is_valid_date(text):
    if not DATE_RE.fullmatch(text):
        return False
    try:
        datetime.date.fromisoformat(text)
    except ValueError:
        return False
    return True


def load_bars(path):
    """Return a dict mapping YYYY-MM-DD -> (open, high, low, close, volume)."""
    bars = {}
    with open(path, "r", encoding="utf-8", errors="replace", newline="") as handle:
        reader = csv.reader(handle)
        next(reader, None)  # skip header row
        for row in reader:
            if len(row) != 6:
                continue
            date_s, open_s, high_s, low_s, close_s, vol_s = (field.strip() for field in row)
            if not is_valid_date(date_s):
                continue
            try:
                open_p = float(open_s)
                high_p = float(high_s)
                low_p = float(low_s)
                close_p = float(close_s)
            except ValueError:
                continue
            if not all(math.isfinite(p) and p > 0.0 for p in (open_p, high_p, low_p, close_p)):
                continue
            if not INT_RE.fullmatch(vol_s):
                continue
            volume = int(vol_s)
            if high_p < max(open_p, close_p, low_p) or low_p > min(open_p, close_p):
                continue
            bars[date_s] = (open_p, high_p, low_p, close_p, volume)
    return bars


def run_bars(args):
    bars = load_bars(args[0])
    for date_s in sorted(bars):
        open_p, high_p, low_p, close_p, volume = bars[date_s]
        sys.stdout.write(f"{date_s} {open_p:.2f} {high_p:.2f} {low_p:.2f} {close_p:.2f} {volume}\n")
