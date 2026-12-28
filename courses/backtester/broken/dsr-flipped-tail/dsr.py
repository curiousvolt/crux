"""Stage 14: compute the Deflated Sharpe Ratio across multiple strategy trials."""
import math
import statistics
import sys

EULER_GAMMA = 0.5772156649015329
NORM = statistics.NormalDist()


def _clean_zero(value):
    return 0.0 if abs(value) < 1e-12 else value


def load_trials(path):
    """Return list of equal-length return lists (N >= 2, T >= 3)."""
    trials = []
    expected_len = None
    with open(path, "r", encoding="utf-8") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line:
                continue
            vals = [float(tok) for tok in line.split()]
            if not all(math.isfinite(v) for v in vals):
                raise ValueError("non-finite return in RETURNS file")
            if expected_len is None:
                expected_len = len(vals)
                if expected_len < 3:
                    raise ValueError("each trial must have at least 3 returns")
            elif len(vals) != expected_len:
                raise ValueError("all trials must have the same number of returns")
            trials.append(vals)
    if len(trials) < 2:
        raise ValueError("RETURNS file must contain at least 2 trials")
    return trials


def compute_dsr(trials):
    """Return (n_trials, best_index, best_sharpe, threshold_sr0, dsr)."""
    n_trials = len(trials)
    t_len = len(trials[0])

    srs = []
    for idx, returns in enumerate(trials):
        mean = sum(returns) / t_len
        var = sum((x - mean) ** 2 for x in returns) / (t_len - 1)
        std = math.sqrt(var)
        if std == 0.0:
            raise ValueError(f"trial {idx} has zero standard deviation")
        srs.append(mean / std)

    best_idx = 0
    best_sr = srs[0]
    for idx in range(1, n_trials):
        if srs[idx] > best_sr:
            best_sr = srs[idx]
            best_idx = idx

    sr_mean = sum(srs) / n_trials
    v_sr = sum((sr - sr_mean) ** 2 for sr in srs) / (n_trials - 1)
    z1 = NORM.inv_cdf(1.0 - 1.0 / n_trials)
    z2 = NORM.inv_cdf(1.0 - 1.0 / (n_trials * math.e))
    sr0 = math.sqrt(v_sr) * ((1.0 - EULER_GAMMA) * z1 + EULER_GAMMA * z2)

    best_returns = trials[best_idx]
    mu = sum(best_returns) / t_len
    m2 = sum((x - mu) ** 2 for x in best_returns) / t_len
    m3 = sum((x - mu) ** 3 for x in best_returns) / t_len
    m4 = sum((x - mu) ** 4 for x in best_returns) / t_len
    skew = m3 / (m2 ** 1.5)
    kurt = m4 / (m2 ** 2)

    denom_sq = 1.0 - skew * best_sr + 0.25 * (kurt - 1.0) * (best_sr ** 2)
    if denom_sq <= 0.0:
        raise ValueError("denominator under square root in DSR is non-positive")
    z_stat = (best_sr - sr0) * math.sqrt(t_len - 1) / math.sqrt(denom_sq)
    dsr = 1.0 - NORM.cdf(z_stat)  # bug: reports the upper tail
    return n_trials, best_idx, best_sr, sr0, dsr


def run_dsr(args):
    if len(args) != 1:
        raise ValueError("usage: dsr RETURNS")
    trials = load_trials(args[0])
    n_trials, best_idx, best_sr, sr0, dsr = compute_dsr(trials)
    sys.stdout.write(
        f"trials {n_trials}\n"
        f"best {best_idx}\n"
        f"sharpe {_clean_zero(best_sr):.6f}\n"
        f"threshold {_clean_zero(sr0):.6f}\n"
        f"dsr {_clean_zero(dsr):.6f}\n"
    )
