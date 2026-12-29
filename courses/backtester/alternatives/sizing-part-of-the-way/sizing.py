"""Stage 13: turn probabilities into target weights, decide when to trade towards them, and compute net returns."""
import math
import sys

from orders import load_full_bars

BAND = 0.15  # leave the position alone while it is this close to the target, as a share of MAXPOS
PART = 0.7   # the part of the way that one order goes


def _clean_zero(value):
    return 0.0 if abs(value) < 1e-12 else value


def load_signals(path, valid_dates):
    """Return dict mapping date -> probability p in [0, 1]."""
    signals = {}
    with open(path, "r", encoding="utf-8") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line:
                continue
            parts = line.split()
            if len(parts) != 2:
                raise ValueError(f"invalid signal line: {line!r}")
            date_s, p_s = parts
            if date_s not in valid_dates:
                raise ValueError(f"signal date not found in bars: {date_s}")
            if date_s in signals:
                raise ValueError(f"duplicate signal for date: {date_s}")
            p = float(p_s)
            if not math.isfinite(p) or p < 0.0 or p > 1.0:
                raise ValueError(f"signal probability must be in [0, 1], got {p_s!r}")
            signals[date_s] = p
    return signals


def next_weight(weight, target, max_pos):
    """Our decision: go part of the way, because part of today's move may be gone tomorrow."""
    if abs(target - weight) > BAND * max_pos:
        weight += PART * (target - weight)
    return weight


def compute_sizing(bars, signals, max_pos, cost_bps):
    """Return (rows, total_return, total_turnover) for decision bars 0 .. n-3."""
    if not math.isfinite(max_pos) or max_pos <= 0.0:
        raise ValueError("MAXPOS must be a finite number > 0")
    if not math.isfinite(cost_bps) or cost_bps < 0.0:
        raise ValueError("COST must be a finite number >= 0")

    cost_rate = cost_bps / 10000.0
    weight = 0.0
    equity = 1.0
    total_turnover = 0.0
    rows = []

    for t in range(len(bars) - 2):
        date_s = bars[t][0]
        target = 0.0
        if date_s in signals:
            target = max(-1.0, min(1.0, 2.0 * signals[date_s] - 1.0)) * max_pos
        previous, weight = weight, next_weight(weight, target, max_pos)
        turnover = abs(weight - previous)
        fwd_ret = bars[t + 2][1] / bars[t + 1][1] - 1.0
        net = weight * fwd_ret - cost_rate * turnover
        equity *= 1.0 + net
        total_turnover += turnover
        rows.append((date_s, target, weight, turnover, net))

    return rows, equity - 1.0, total_turnover


def run_size(args):
    if len(args) != 4:
        raise ValueError("usage: size BARS SIGNALS MAXPOS COST")
    bars = load_full_bars(args[0])
    valid_dates = {bar[0] for bar in bars}
    signals = load_signals(args[1], valid_dates)
    max_pos = float(args[2])
    cost_bps = float(args[3])
    rows, total_return, total_turnover = compute_sizing(bars, signals, max_pos, cost_bps)
    for date_s, *numbers in rows:
        sys.stdout.write(" ".join([date_s] + [f"{_clean_zero(value):.6f}" for value in numbers]) + "\n")
    sys.stdout.write(f"total_return {_clean_zero(total_return):.6f}\n")
    sys.stdout.write(f"total_turnover {_clean_zero(total_turnover):.6f}\n")
