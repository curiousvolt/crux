"""Stage 8 (broken): computes vol10 across the full series, leaking future volatility."""
import statistics
import sys

from orders import load_full_bars

WINDOW = 10


def _clean_zero(value):
    return 0.0 if abs(value) < 1e-12 else value


def compute_features(bars):
    closes = [bar[4] for bar in bars]
    returns = [None] + [closes[i] / closes[i - 1] - 1.0 for i in range(1, len(closes))]
    if len(bars) <= WINDOW:
        return []
    full_vol = statistics.stdev(returns[1:])  # bug: leaks future returns into every bar

    rows = []
    for t in range(WINDOW, len(bars)):
        ret1 = returns[t]
        mom5 = closes[t] / closes[t - 5] - 1.0
        sma10 = statistics.fmean(closes[t - WINDOW + 1 : t + 1])
        sma_gap = closes[t] / sma10 - 1.0
        rows.append((bars[t][0], ret1, mom5, full_vol, sma_gap))
    return rows


def run_features(args):
    if len(args) != 1:
        raise ValueError("usage: features BARS")
    bars = load_full_bars(args[0])
    for date_s, ret1, mom5, vol10, sma_gap in compute_features(bars):
        sys.stdout.write(
            f"{date_s} {_clean_zero(ret1):.6f} {_clean_zero(mom5):.6f} "
            f"{_clean_zero(vol10):.6f} {_clean_zero(sma_gap):.6f}\n"
        )
