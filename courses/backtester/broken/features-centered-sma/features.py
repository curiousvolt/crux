"""Stage 8 (broken): computes sma_gap with a centered window that peeks at future bars."""
import statistics
import sys

from orders import load_full_bars

WINDOW = 10


def _clean_zero(value):
    return 0.0 if abs(value) < 1e-12 else value


def compute_features(bars):
    closes = [bar[4] for bar in bars]
    returns = [None] + [closes[i] / closes[i - 1] - 1.0 for i in range(1, len(closes))]

    rows = []
    for t in range(WINDOW, len(bars)):
        ret1 = returns[t]
        mom5 = closes[t] / closes[t - 5] - 1.0
        vol10 = statistics.stdev(returns[t - WINDOW + 1 : t + 1])
        # bug: centered window includes closes after t
        end = min(len(closes), t + 6)
        start = max(0, end - WINDOW)
        sma10 = statistics.fmean(closes[start:end])
        sma_gap = closes[t] / sma10 - 1.0
        rows.append((bars[t][0], ret1, mom5, vol10, sma_gap))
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
