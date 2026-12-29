"""Stage 2: compute total return, annualized volatility, Sharpe ratio, and max drawdown."""
import math
import statistics
import sys

TRADING_DAYS = 252.0
ZERO_STD = 1e-12


def compute_metrics(equities):
    """Return (total_return, volatility, sharpe, max_drawdown) from an equity series."""
    if len(equities) < 3:
        raise ValueError("metrics requires at least 3 equity values")
    if any(not math.isfinite(value) or value <= 0.0 for value in equities):
        raise ValueError("all equity values must be finite and above 0")

    total_return = equities[-1] / equities[0] - 1.0
    returns = [(equities[i] - equities[i - 1]) / equities[i - 1] for i in range(1, len(equities))]
    mean = statistics.mean(returns)
    std = statistics.stdev(returns)  # ddof=1

    scale = math.sqrt(TRADING_DAYS)
    if std < ZERO_STD:
        volatility = 0.0
        sharpe = 0.0
    else:
        volatility = std * scale
        sharpe = (mean / std) * scale

    peak = equities[0]
    max_dd = 0.0
    for value in equities:
        if value > peak:
            peak = value
        drawdown = (peak - value) / peak
        if drawdown > max_dd:
            max_dd = drawdown

    return total_return, volatility, sharpe, max_dd


def run_metrics(args):
    with open(args[0], "r", encoding="utf-8") as handle:
        equities = [float(line.strip()) for line in handle if line.strip()]
    total_return, volatility, sharpe, max_dd = compute_metrics(equities)
    sys.stdout.write(
        f"total_return {total_return:.6f}\n"
        f"volatility {volatility:.6f}\n"
        f"sharpe {sharpe:.6f}\n"
        f"max_drawdown {max_dd:.6f}\n"
    )
