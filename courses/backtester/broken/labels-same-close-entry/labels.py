"""Stage 9 (broken): enters at decision bar's close c[t] instead of next bar's open o[t+1]."""
import sys

from orders import load_full_bars


def _clean_zero(value):
    return 0.0 if abs(value) < 1e-12 else value


def compute_labels(bars, horizon):
    if horizon < 1:
        raise ValueError("H must be an integer >= 1")

    rows = []
    for t in range(len(bars) - horizon):
        entry_price = bars[t][4]  # bug: uses decision bar's close instead of o[t+1]
        exit_bar = bars[t + horizon]
        ret = exit_bar[4] / entry_price - 1.0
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
