"""Stage 15 (broken): chooses ALPHA by holdout return instead of development Sharpe."""
import datetime
import math
import re
import sys

from dsr import compute_dsr
from features import WINDOW, compute_features
from labels import compute_labels
from orders import load_full_bars
from ridge import fit_ridge, predict_ridge

DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _clean_zero(value):
    return 0.0 if abs(value) < 1e-12 else value


def _parse_date(value):
    if not DATE_RE.fullmatch(value):
        raise ValueError(f"HOLDOUT must be YYYY-MM-DD, got {value!r}")
    datetime.date.fromisoformat(value)
    return value


def _parse_positive_int(value, name):
    try:
        parsed = int(value)
    except ValueError:
        raise ValueError(f"{name} must be an integer >= 1, got {value!r}") from None
    if parsed < 1 or str(parsed) != value.strip():
        raise ValueError(f"{name} must be an integer >= 1, got {value!r}")
    return parsed


def _period_sharpe(returns):
    t_len = len(returns)
    if t_len < 2:
        return 0.0
    mean = sum(returns) / t_len
    var = sum((x - mean) ** 2 for x in returns) / (t_len - 1)
    std = math.sqrt(var)
    if std == 0.0:
        return 0.0
    return mean / std


def _simulate_net(bars, pred_bars, preds, cost_bps):
    cost_rate = cost_bps / 10000.0
    prev_weight = 0.0
    equity = 1.0
    total_turnover = 0.0
    nets = []
    for t, pred in zip(pred_bars, preds):
        weight = 1.0 if pred > 0.0 else 0.0
        turnover = abs(weight - prev_weight)
        prev_weight = weight
        fwd_ret = bars[t + 2][1] / bars[t + 1][1] - 1.0
        net = weight * fwd_ret - cost_rate * turnover
        nets.append(net)
        total_turnover += turnover
        equity *= 1.0 + net
    return nets, equity - 1.0, total_turnover


def _walk_forward_predict(dev_bars, feat_by_t, label_by_t, train_size, test_size, alpha):
    pred_bars = []
    preds = []
    k = 0
    while True:
        start = train_size + k * test_size
        block = dev_bars[start : start + test_size]
        if not block:
            break
        s = block[0]
        train_idx = [i for i in dev_bars if i + 1 <= s][-train_size:]
        if train_idx:
            train_xs = [feat_by_t[i] for i in train_idx]
            train_ys = [label_by_t[i] for i in train_idx]
            intercept, coef = fit_ridge(train_xs, train_ys, alpha)
            test_xs = [feat_by_t[t] for t in block]
            pred_bars.extend(block)
            preds.extend(predict_ridge(intercept, coef, test_xs))
        k += 1
    return pred_bars, preds


def _predict_holdout(dev_bars, holdout_bars, feat_by_t, label_by_t, train_size, alpha):
    if not holdout_bars:
        return []
    s0 = holdout_bars[0]
    train_idx = [i for i in dev_bars if i + 1 <= s0][-train_size:]
    if not train_idx:
        raise ValueError("no eligible development bars to train the holdout model")
    train_xs = [feat_by_t[i] for i in train_idx]
    train_ys = [label_by_t[i] for i in train_idx]
    intercept, coef = fit_ridge(train_xs, train_ys, alpha)
    test_xs = [feat_by_t[t] for t in holdout_bars]
    return predict_ridge(intercept, coef, test_xs)


def run_pipeline(args):
    if len(args) < 7:
        raise ValueError("usage: pipeline BARS HOLDOUT COST TRAIN TEST ALPHA ALPHA [ALPHA ...]")

    bars_path = args[0]
    holdout = _parse_date(args[1])
    cost_bps = float(args[2])
    if not math.isfinite(cost_bps) or cost_bps < 0.0:
        raise ValueError("COST must be a finite number >= 0")
    train_size = _parse_positive_int(args[3], "TRAIN")
    test_size = _parse_positive_int(args[4], "TEST")

    alpha_strs = args[5:]
    alphas = []
    for raw in alpha_strs:
        alpha = float(raw)
        if not math.isfinite(alpha) or alpha <= 0.0:
            raise ValueError(f"ALPHA must be a finite number > 0, got {raw!r}")
        alphas.append(alpha)

    bars = load_full_bars(bars_path)
    n = len(bars)
    feat_rows = compute_features(bars)
    label_rows = compute_labels(bars, 1)
    feat_by_t = {t: list(feat_rows[t - WINDOW][1:]) for t in range(WINDOW, n)}
    label_by_t = {t: label_rows[t][2] for t in range(n - 1)}

    dev_bars = [t for t in range(WINDOW, n - 2) if bars[t + 2][0] < holdout]
    holdout_bars = [t for t in range(WINDOW, n - 2) if bars[t][0] >= holdout]

    dev_net_series = []
    dev_sharpes = []
    for alpha in alphas:
        pred_bars, preds = _walk_forward_predict(
            dev_bars, feat_by_t, label_by_t, train_size, test_size, alpha
        )
        if len(pred_bars) < 3:
            raise ValueError("need at least 3 predicted development bars to compute DSR")
        nets, _, _ = _simulate_net(bars, pred_bars, preds, cost_bps)
        dev_net_series.append(nets)
        dev_sharpes.append(_period_sharpe(nets))

    _, _, _, _, dsr_val = compute_dsr(dev_net_series)

    # BUG: picks ALPHA using holdout return instead of development Sharpe.
    best_idx = 0
    best_hold_ret = None
    best_hold_turn = 0.0
    for idx, alpha in enumerate(alphas):
        holdout_preds = _predict_holdout(
            dev_bars, holdout_bars, feat_by_t, label_by_t, train_size, alpha
        )
        _, h_ret, h_turn = _simulate_net(bars, holdout_bars, holdout_preds, cost_bps)
        if best_hold_ret is None or h_ret > best_hold_ret:
            best_idx = idx
            best_hold_ret = h_ret
            best_hold_turn = h_turn

    chosen_str = alpha_strs[best_idx]
    test_return = best_hold_ret
    test_turnover = best_hold_turn

    for raw_alpha, sr in zip(alpha_strs, dev_sharpes):
        sys.stdout.write(f"alpha {raw_alpha} dev_sharpe {_clean_zero(sr):.6f}\n")
    sys.stdout.write(f"chosen {chosen_str}\n")
    sys.stdout.write(f"dsr {_clean_zero(dsr_val):.6f}\n")
    sys.stdout.write(f"test_bars {len(holdout_bars)}\n")
    sys.stdout.write(f"test_return {_clean_zero(test_return):.6f}\n")
    sys.stdout.write(f"test_turnover {_clean_zero(test_turnover):.6f}\n")
