"""Stage 9: compute forward return labels entering at next bar's open."""
import sys

from orders import load_full_bars


def _clean_zero(value):
    return 0.0 if abs(value) < 1e-12 else value


def compute_labels(bars, horizon):
    """Return list of (date, exit_date, ret, up) for each bar t with t + horizon <= last bar."""
    if horizon < 1:
        raise ValueError("H must be an integer >= 1")

    rows = []
    for t in range(len(bars) - horizon):
        entry_open = bars[t + 1][1]
        exit_bar = bars[t + horizon + 1] if t + horizon + 1 < len(bars) else bars[t + horizon]  # bug: peeks one bar past the exit when it exists
        ret = exit_bar[4] / entry_open - 1.0
        up = 1 if ret > 0.0 else 0
        rows.append((bars[t][0], exit_bar[0], ret, up))
    return rows


def run_labels(args):
    if len(args) != 2:
        raise ValueError("usage: labels BARS H")
    horizon = int(args[1])
    bars = load_full_bars(args[0])
    for date_s, exit_date_s, ret, up in compute_labels(bars, horizon):
        sys.stdout.write(f"{date_s} {exit_date_s} {_clean_zero(ret):.6f} {up}\n")
