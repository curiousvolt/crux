"""Stage 15: real-data. `pipeline BARS HOLDOUT COST TRAIN TEST ALPHA ALPHA [ALPHA ...]`."""
import csv
import datetime
import importlib.util
import io
import math
import re
import statistics
import sys
import zipfile
from pathlib import Path


def _load_kit():
    name = "backtester_kit"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parent / "kit.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


kit = _load_kit()
from crux_test import Fail  # noqa: E402

HEADER = "date,open,high,low,close,volume"
EULER_GAMMA = 0.5772156649015329
NORM = statistics.NormalDist()
TOL = 0.00001
WINDOW = 10

CHOSEN_RE = re.compile(r"chosen (\S+)")
DSR_RE = re.compile(r"dsr (\d+\.\d{6})")
TEST_BARS_RE = re.compile(r"test_bars (\d+)")
TEST_RET_RE = re.compile(r"test_return (-?\d+\.\d{6})")
TEST_TURN_RE = re.compile(r"test_turnover (\d+\.\d{6})")


def cut_lines(lines, limit=16):
    lines = list(lines)
    text = "\n".join(lines[:limit])
    if len(lines) > limit:
        text += f"\n... ({len(lines)} lines in total)"
    return text if lines else "(nothing)"


def format_bars_csv(bars):
    rows = [HEADER]
    for date_s, open_p, high_p, low_p, close_p, vol in bars:
        open_s = open_p if isinstance(open_p, str) else f"{open_p:.2f}"
        high_s = high_p if isinstance(high_p, str) else f"{high_p:.2f}"
        low_s = low_p if isinstance(low_p, str) else f"{low_p:.2f}"
        close_s = close_p if isinstance(close_p, str) else f"{close_p:.2f}"
        rows.append(f"{date_s},{open_s},{high_s},{low_s},{close_s},{vol}")
    return "\n".join(rows) + "\n"


def _solve_linear(matrix, rhs):
    k = len(rhs)
    aug = [list(matrix[i]) + [rhs[i]] for i in range(k)]
    for col in range(k):
        pivot_row = max(range(col, k), key=lambda r: abs(aug[r][col]))
        if abs(aug[pivot_row][col]) < 1e-15:
            raise ValueError("singular matrix")
        if pivot_row != col:
            aug[col], aug[pivot_row] = aug[pivot_row], aug[col]
        pivot_vals = aug[col]
        pivot = pivot_vals[col]
        for row in range(col + 1, k):
            factor = aug[row][col] / pivot
            if factor == 0.0:
                continue
            target = aug[row]
            for j in range(col, k + 1):
                target[j] -= factor * pivot_vals[j]
    sol = [0.0] * k
    for row in range(k - 1, -1, -1):
        total = aug[row][k]
        row_vals = aug[row]
        for j in range(row + 1, k):
            total -= row_vals[j] * sol[j]
        sol[row] = total / row_vals[row]
    return sol


def _fit_and_predict_ridge(train_xs, train_ys, test_xs, alpha):
    n = len(train_xs)
    k = len(train_xs[0])
    x_mean = [sum(row[j] for row in train_xs) / n for j in range(k)]
    y_mean = sum(train_ys) / n
    ata = [[0.0] * k for _ in range(k)]
    aty = [0.0] * k
    for row, y in zip(train_xs, train_ys):
        yc = y - y_mean
        xc = [row[j] - x_mean[j] for j in range(k)]
        for i in range(k):
            xci = xc[i]
            aty[i] += xci * yc
            for j in range(i, k):
                ata[i][j] += xci * xc[j]
    for i in range(k):
        ata[i][i] += alpha
        for j in range(i + 1, k):
            ata[j][i] = ata[i][j]
    coef = _solve_linear(ata, aty)
    intercept = y_mean - sum(x_mean[j] * coef[j] for j in range(k))
    return [intercept + sum(c * v for c, v in zip(coef, row)) for row in test_xs]


def _period_sharpe(returns):
    t_len = len(returns)
    if t_len < 2:
        return 0.0
    mean = sum(returns) / t_len
    var = sum((x - mean) ** 2 for x in returns) / (t_len - 1)
    std = math.sqrt(var)
    return 0.0 if std == 0.0 else mean / std


def _compute_dsr(trials):
    n_trials = len(trials)
    t_len = len(trials[0])
    srs = []
    for row in trials:
        mean = sum(row) / t_len
        var = sum((x - mean) ** 2 for x in row) / (t_len - 1)
        std = math.sqrt(var)
        if std == 0.0:
            raise ValueError("zero std in trial")
        srs.append(mean / std)
    best_idx = 0
    best_sr = srs[0]
    for i in range(1, n_trials):
        if srs[i] > best_sr:
            best_sr = srs[i]
            best_idx = i
    sr_mean = sum(srs) / n_trials
    v_sr = sum((sr - sr_mean) ** 2 for sr in srs) / (n_trials - 1)
    z1 = NORM.inv_cdf(1.0 - 1.0 / n_trials)
    z2 = NORM.inv_cdf(1.0 - 1.0 / (n_trials * math.e))
    sr0 = math.sqrt(v_sr) * ((1.0 - EULER_GAMMA) * z1 + EULER_GAMMA * z2)
    best_r = trials[best_idx]
    mu = sum(best_r) / t_len
    m2 = sum((x - mu) ** 2 for x in best_r) / t_len
    m3 = sum((x - mu) ** 3 for x in best_r) / t_len
    m4 = sum((x - mu) ** 4 for x in best_r) / t_len
    skew = m3 / (m2 ** 1.5)
    kurt = m4 / (m2 ** 2)
    denom_sq = 1.0 - skew * best_sr + 0.25 * (kurt - 1.0) * (best_sr ** 2)
    if denom_sq <= 0.0:
        raise ValueError("non-positive denominator in DSR")
    z_stat = (best_sr - sr0) * math.sqrt(t_len - 1) / math.sqrt(denom_sq)
    return NORM.cdf(z_stat), denom_sq


def _simulate_net(bars, pred_bars, preds, cost_bps):
    cost_rate = cost_bps / 10000.0
    prev_w = 0.0
    equity = 1.0
    total_turn = 0.0
    nets = []
    for t, pred in zip(pred_bars, preds):
        w = 1.0 if pred > 0.0 else 0.0
        turn = abs(w - prev_w)
        prev_w = w
        fwd = bars[t + 2][1] / bars[t + 1][1] - 1.0
        net = w * fwd - cost_rate * turn
        nets.append(net)
        total_turn += turn
        equity *= 1.0 + net
    return nets, equity - 1.0, total_turn


def _features_and_labels(bars):
    closes = [b[4] for b in bars]
    rets = [None] + [closes[i] / closes[i - 1] - 1.0 for i in range(1, len(closes))]
    feats = {}
    for t in range(WINDOW, len(bars)):
        ret1 = rets[t]
        mom5 = closes[t] / closes[t - 5] - 1.0
        vol10 = statistics.stdev(rets[t - 9 : t + 1])
        sma10 = sum(closes[t - 9 : t + 1]) / 10.0
        sma_gap = closes[t] / sma10 - 1.0
        feats[t] = [ret1, mom5, vol10, sma_gap]
    labels = {t: bars[t + 1][4] / bars[t + 1][1] - 1.0 for t in range(len(bars) - 1)}
    return feats, labels


def expected_pipeline(bars, holdout, cost_bps, train_size, test_size, alphas, leak_offset=1, holdout_cost_bps=None):
    """Independent stdlib computation of stage 15 pipeline output.

    leak_offset=1 means eligible training bars satisfy i + 1 <= s (honest).
    leak_offset=0 reproduces the common bug i <= s (for diagnostic hints only).
    """
    if holdout_cost_bps is None:
        holdout_cost_bps = cost_bps
    n = len(bars)
    feats, labels = _features_and_labels(bars)
    dev_bars = [t for t in range(WINDOW, n - 2) if bars[t + 2][0] < holdout]
    holdout_bars = [t for t in range(WINDOW, n - 2) if bars[t][0] >= holdout]

    dev_sharpes = []
    dev_nets = []
    for alpha in alphas:
        pred_bars = []
        preds = []
        k = 0
        while True:
            start = train_size + k * test_size
            block = dev_bars[start : start + test_size]
            if not block:
                break
            s = block[0]
            train_idx = [i for i in dev_bars if i + leak_offset <= s][-train_size:]
            if train_idx:
                train_xs = [feats[i] for i in train_idx]
                train_ys = [labels[i] for i in train_idx]
                test_xs = [feats[t] for t in block]
                pred_bars.extend(block)
                preds.extend(_fit_and_predict_ridge(train_xs, train_ys, test_xs, alpha))
            k += 1
        if len(pred_bars) < 3:
            raise ValueError("too few dev predictions")
        nets, _, _ = _simulate_net(bars, pred_bars, preds, cost_bps)
        dev_nets.append(nets)
        dev_sharpes.append(_period_sharpe(nets))

    best_idx = 0
    best_sr = dev_sharpes[0]
    for i in range(1, len(dev_sharpes)):
        if dev_sharpes[i] > best_sr:
            best_sr = dev_sharpes[i]
            best_idx = i

    dsr_val, denom_sq = _compute_dsr(dev_nets)

    holdout_returns = []
    holdout_turnovers = []
    if holdout_bars:
        s0 = holdout_bars[0]
        train_idx = [i for i in dev_bars if i + 1 <= s0][-train_size:]
        train_xs = [feats[i] for i in train_idx]
        train_ys = [labels[i] for i in train_idx]
        test_xs = [feats[t] for t in holdout_bars]
        for alpha in alphas:
            preds = _fit_and_predict_ridge(train_xs, train_ys, test_xs, alpha)
            _, h_ret, h_turn = _simulate_net(bars, holdout_bars, preds, holdout_cost_bps)
            holdout_returns.append(h_ret)
            holdout_turnovers.append(h_turn)
    else:
        holdout_returns = [0.0] * len(alphas)
        holdout_turnovers = [0.0] * len(alphas)

    return {
        "dev_sharpes": dev_sharpes,
        "best_idx": best_idx,
        "dsr": dsr_val,
        "denom_sq": denom_sq,
        "test_bars": len(holdout_bars),
        "test_return": holdout_returns[best_idx],
        "test_turnover": holdout_turnovers[best_idx],
        "holdout_returns": holdout_returns,
        "holdout_turnovers": holdout_turnovers,
    }


def _clean_zero(value):
    return 0.0 if abs(value) < 1e-12 else value


def _format_expected(alpha_strs, want):
    lines = [
        f"alpha {raw_a} dev_sharpe {_clean_zero(sr):.6f}"
        for raw_a, sr in zip(alpha_strs, want["dev_sharpes"])
    ]
    lines.append(f"chosen {alpha_strs[want['best_idx']]}")
    lines.append(f"dsr {_clean_zero(want['dsr']):.6f}")
    lines.append(f"test_bars {want['test_bars']}")
    lines.append(f"test_return {_clean_zero(want['test_return']):.6f}")
    lines.append(f"test_turnover {_clean_zero(want['test_turnover']):.6f}")
    return lines


def check(ctx, index, label, bars_csv_rows, bars_float, holdout, cost_bps, train_size, test_size, alpha_strs):
    bars_path = ctx.write(f"bars_{index}.csv", format_bars_csv(bars_csv_rows).encode("utf-8"))
    cost_arg = f"{cost_bps:g}"
    alphas = [float(a) for a in alpha_strs]
    ran = f"pipeline {bars_path.name} {holdout} {cost_arg} {train_size} {test_size} " + " ".join(alpha_strs)
    res = ctx.run("pipeline", bars_path, holdout, cost_arg, str(train_size), str(test_size), *alpha_strs, about=label)
    lines = res.lines()

    want = expected_pipeline(bars_float, holdout, cost_bps, train_size, test_size, alphas)
    want_lines = _format_expected(alpha_strs, want)

    if len(lines) != len(want_lines):
        raise Fail(
            f"`{ran}` printed {len(lines)} lines for {label}, expected {len(want_lines)}.",
            cut_lines(want_lines),
            cut_lines(lines),
        )

    n_alphas = len(alpha_strs)
    leak_want = None

    for i, (line, raw_a, want_sr) in enumerate(zip(lines[:n_alphas], alpha_strs, want["dev_sharpes"])):
        pat = re.compile(rf"alpha {re.escape(raw_a)} dev_sharpe (-?\d+\.\d{{6}})")
        match = pat.fullmatch(line)
        if not match:
            raise Fail(
                f"`{ran}` printed line {i + 1} in the wrong format for {label}: {line[:80]!r}. "
                "Print each ALPHA exactly as given on the command line.",
                want_lines[i],
                line,
            )
        got_sr = float(match.group(1))
        if abs(got_sr - want_sr) > TOL:
            hint = ""
            if leak_want is None:
                try:
                    leak_want = expected_pipeline(
                        bars_float, holdout, cost_bps, train_size, test_size, alphas, leak_offset=0
                    )
                except ValueError:
                    leak_want = False
            if leak_want and abs(got_sr - leak_want["dev_sharpes"][i]) <= TOL:
                hint = (
                    " Look-ahead leak: a training bar i is eligible only when i + 1 <= s "
                    "(not i <= s), because y(i) is unknown until the close of bar i + 1."
                )
            raise Fail(
                f"`{ran}` printed dev_sharpe {got_sr:.6f} for alpha {raw_a} ({label}), "
                f"expected {want_sr:.6f}.{hint}",
                want_lines[i],
                line,
            )

    chosen_m = CHOSEN_RE.fullmatch(lines[n_alphas])
    dsr_m = DSR_RE.fullmatch(lines[n_alphas + 1])
    tb_m = TEST_BARS_RE.fullmatch(lines[n_alphas + 2])
    tr_m = TEST_RET_RE.fullmatch(lines[n_alphas + 3])
    tt_m = TEST_TURN_RE.fullmatch(lines[n_alphas + 4])

    if not all((chosen_m, dsr_m, tb_m, tr_m, tt_m)):
        raise Fail(
            f"`{ran}` printed one or more summary lines in the wrong format for {label}.",
            cut_lines(want_lines[n_alphas:]),
            cut_lines(lines[n_alphas:]),
        )

    got_chosen = chosen_m.group(1)
    want_chosen = alpha_strs[want["best_idx"]]
    if got_chosen != want_chosen:
        hint = ""
        best_hold_idx = max(range(len(alphas)), key=lambda i: want["holdout_returns"][i])
        if got_chosen == alpha_strs[best_hold_idx] and best_hold_idx != want["best_idx"]:
            hint = " Pick chosen strictly by highest development Sharpe, never by holdout result."
        raise Fail(
            f"`{ran}` printed chosen {got_chosen} for {label}, expected {want_chosen}.{hint}",
            want_lines[n_alphas],
            lines[n_alphas],
        )

    got_dsr = float(dsr_m.group(1))
    if abs(got_dsr - want["dsr"]) > TOL:
        raise Fail(
            f"`{ran}` printed dsr {got_dsr:.6f} for {label}, expected {want['dsr']:.6f}.",
            want_lines[n_alphas + 1],
            lines[n_alphas + 1],
        )

    got_tb = int(tb_m.group(1))
    if got_tb != want["test_bars"]:
        raise Fail(
            f"`{ran}` printed test_bars {got_tb} for {label}, expected {want['test_bars']}.",
            want_lines[n_alphas + 2],
            lines[n_alphas + 2],
        )

    got_tr = float(tr_m.group(1))
    if abs(got_tr - want["test_return"]) > TOL:
        hint = ""
        if cost_bps > 0 and want["test_turnover"] > 0:
            try:
                nocost = expected_pipeline(
                    bars_float, holdout, cost_bps, train_size, test_size, alphas, holdout_cost_bps=0.0
                )
                if abs(got_tr - nocost["test_return"]) <= TOL:
                    hint = " Holdout must deduct trading costs (COST / 10000 * abs(w - previous))."
            except ValueError:
                pass
        raise Fail(
            f"`{ran}` printed test_return {got_tr:.6f} for {label}, expected {want['test_return']:.6f}.{hint}",
            want_lines[n_alphas + 3],
            lines[n_alphas + 3],
        )

    got_tt = float(tt_m.group(1))
    if abs(got_tt - want["test_turnover"]) > TOL:
        raise Fail(
            f"`{ran}` printed test_turnover {got_tt:.6f} for {label}, expected {want['test_turnover']:.6f}.",
            want_lines[n_alphas + 4],
            lines[n_alphas + 4],
        )

    return lines


def _check_leak(ctx, label, base_bars, holdout, cost_bps, train_size, test_size, alpha_strs, base_lines):
    mutated = []
    rng = ctx.rng
    for date_s, open_p, high_p, low_p, close_p, vol in base_bars:
        if date_s >= holdout:
            scale = rng.uniform(1.5, 2.5)
            new_o = round(open_p * scale, 2)
            new_c = round(new_o * rng.choice([0.82, 1.22]), 2)
            new_l = max(0.01, round(min(new_o, new_c) - 1.0, 2))
            new_h = round(max(new_o, new_c) + 1.0, 2)
            mutated.append((date_s, new_o, new_h, new_l, new_c, vol + 777))
        else:
            mutated.append((date_s, open_p, high_p, low_p, close_p, vol))

    bars_path = ctx.write(f"bars_leak_{label}.csv", format_bars_csv(mutated).encode("utf-8"))
    cost_arg = f"{cost_bps:g}"
    res = ctx.run(
        "pipeline",
        bars_path,
        holdout,
        cost_arg,
        str(train_size),
        str(test_size),
        *alpha_strs,
        about=f"holdout leak check ({label})",
    )
    mut_lines = res.lines()
    prefix_len = len(alpha_strs) + 2
    want_prefix = base_lines[:prefix_len]
    got_prefix = mut_lines[:prefix_len]
    if got_prefix != want_prefix:
        raise Fail(
            f"Holdout leak detected in {label}: changing only bars from {holdout} onward changed "
            "the `alpha`, `chosen`, or `dsr` lines. Nothing on or after HOLDOUT may affect development "
            "selection or DSR.",
            cut_lines(want_prefix),
            cut_lines(got_prefix),
        )


def _generate_random_bars(rng, count, start_date):
    bars = []
    current = start_date
    price = 1000.0
    for i in range(count):
        if i > 0:
            current += datetime.timedelta(days=rng.randint(1, 3))
        gap = rng.gauss(0.0, 0.004)
        ret = max(-0.15, min(0.15, rng.gauss(0.0005, 0.022)))
        open_p = max(10.0, round(price * (1.0 + gap), 2))
        close_p = max(10.0, round(open_p * (1.0 + ret), 2))
        low_p = max(0.01, round(min(open_p, close_p) - rng.uniform(0.5, 12.0), 2))
        high_p = round(max(open_p, close_p) + rng.uniform(0.5, 12.0), 2)
        vol = rng.randint(500, 50000)
        bars.append((current.isoformat(), open_p, high_p, low_p, close_p, vol))
        price = close_p
    return bars


def _generate_regime_bars(rng, count, holdout_idx, start_date):
    bars = []
    current = start_date
    price = 1000.0
    prev_r = 0.015
    for i in range(count):
        if i > 0:
            current += datetime.timedelta(days=rng.randint(1, 2))
        sign = 1.0 if prev_r >= 0.0 else -1.0
        if i < holdout_idx:
            ret = 0.012 * sign + rng.gauss(0.0, 0.014)
        else:
            ret = -0.012 * sign + rng.gauss(0.0, 0.014)
        ret = max(-0.18, min(0.18, ret))
        gap = rng.gauss(0.0, 0.002)
        open_p = max(10.0, round(price * (1.0 + gap), 2))
        close_p = max(10.0, round(open_p * (1.0 + ret), 2))
        low_p = max(0.01, round(min(open_p, close_p) - rng.uniform(0.5, 12.0), 2))
        high_p = round(max(open_p, close_p) + rng.uniform(0.5, 12.0), 2)
        vol = rng.randint(500, 50000)
        bars.append((current.isoformat(), open_p, high_p, low_p, close_p, vol))
        prev_r = close_p / open_p - 1.0
        price = close_p
    return bars


def _no_near_tie(dev_sharpes, best_idx):
    best_sr = dev_sharpes[best_idx]
    for i, sr in enumerate(dev_sharpes):
        if i != best_idx and 0.0 < abs(best_sr - sr) <= 1e-5:
            return False
    return True


def make_valid_case(rng, count, holdout_idx, start_date, cost_bps, train_size, test_size, alpha_strs):
    alphas = [float(a) for a in alpha_strs]
    for _ in range(200):
        bars = _generate_random_bars(rng, count, start_date)
        holdout = bars[holdout_idx][0]
        try:
            want = expected_pipeline(bars, holdout, cost_bps, train_size, test_size, alphas)
        except ValueError:
            continue
        if (
            want["denom_sq"] > 0.05
            and want["test_turnover"] > 0.0
            and _no_near_tie(want["dev_sharpes"], want["best_idx"])
        ):
            return bars, holdout
    raise RuntimeError(f"internal test error: could not generate valid case (count={count}, cost={cost_bps})")


def make_holdout_diff_case(rng, count, holdout_idx, start_date, cost_bps, train_size, test_size, alpha_strs):
    alphas = [float(a) for a in alpha_strs]
    for _ in range(200):
        bars = _generate_regime_bars(rng, count, holdout_idx, start_date)
        holdout = bars[holdout_idx][0]
        try:
            want = expected_pipeline(bars, holdout, cost_bps, train_size, test_size, alphas)
        except ValueError:
            continue
        best_dev = want["best_idx"]
        best_hold = max(range(len(alphas)), key=lambda i: want["holdout_returns"][i])
        if (
            want["denom_sq"] > 0.05
            and want["test_turnover"] > 0.0
            and best_hold != best_dev
            and want["holdout_returns"][best_hold] - want["holdout_returns"][best_dev] > 0.001
            and _no_near_tie(want["dev_sharpes"], best_dev)
        ):
            return bars, holdout
    raise RuntimeError("internal test error: could not generate regime-shift case where holdout winner differs")


def load_binance_bars():
    """Download/verify the 36 monthly BTCUSDT 1d zips listed in tests/binance.sha256."""
    bars_by_date = {}
    manifest = kit.load_binance_manifest()
    if not manifest:
        raise RuntimeError("tests/binance.sha256 is empty")
    for filename, _sha in manifest:
        zip_path = kit.vendor(filename)
        with zipfile.ZipFile(zip_path, "r") as zf:
            csv_names = [name for name in zf.namelist() if name.endswith(".csv")]
            if len(csv_names) != 1:
                raise RuntimeError(f"Expected exactly 1 CSV inside {filename}, found {csv_names}")
            with zf.open(csv_names[0], "r") as raw:
                text = io.TextIOWrapper(raw, encoding="utf-8", newline="")
                for row in csv.reader(text):
                    if not row or len(row) < 6:
                        continue
                    open_time_ms = int(row[0])
                    date_s = datetime.datetime.fromtimestamp(
                        open_time_ms // 1000, tz=datetime.timezone.utc
                    ).date().isoformat()
                    open_s = row[1].strip()
                    high_s = row[2].strip()
                    low_s = row[3].strip()
                    close_s = row[4].strip()
                    vol_i = int(float(row[5]))
                    bars_by_date[date_s] = (open_s, high_s, low_s, close_s, vol_i)
    dates = sorted(bars_by_date)
    csv_rows = [(d, *bars_by_date[d]) for d in dates]
    float_rows = [(d, float(o), float(h), float(l), float(c), v) for d, o, h, l, c, v in csv_rows]
    return csv_rows, float_rows


def run(ctx):
    rng = ctx.rng

    bars0, hold0 = make_valid_case(rng, 120, 85, datetime.date(2023, 1, 2), 10.0, 25, 10, ["0.01", "0.1", "1"])
    bars1, hold1 = make_valid_case(rng, 150, 105, datetime.date(2022, 6, 1), 25.0, 40, 15, ["0.001", "0.05", "0.5", "5"])
    bars2, hold2 = make_valid_case(rng, 130, 90, datetime.date(2023, 3, 1), 15.0, 30, 12, ["0.10", "1.00", "10.0"])
    bars3, hold3 = make_valid_case(rng, 110, 75, datetime.date(2024, 1, 1), 0.0, 20, 7, ["0.01", "1", "100"])
    bars4, hold4 = make_holdout_diff_case(rng, 190, 130, datetime.date(2022, 1, 3), 10.0, 60, 15, ["0.0001", "0.01", "1", "10"])
    bars5, hold5 = make_holdout_diff_case(rng, 160, 110, datetime.date(2023, 2, 1), 30.0, 45, 12, ["0.0005", "0.05", "5"])

    cases = [
        ("generated 120 bars (COST=10, TRAIN=25, TEST=10)", bars0, hold0, 10.0, 25, 10, ["0.01", "0.1", "1"]),
        ("generated 150 bars (COST=25, TRAIN=40, TEST=15, 4 alphas)", bars1, hold1, 25.0, 40, 15, ["0.001", "0.05", "0.5", "5"]),
        ("exact alpha string echo (0.10, 1.00, 10.0; COST=15)", bars2, hold2, 15.0, 30, 12, ["0.10", "1.00", "10.0"]),
        ("zero cost with partial last block (COST=0, TRAIN=20, TEST=7)", bars3, hold3, 0.0, 20, 7, ["0.01", "1", "100"]),
        ("regime shift where holdout winner differs from dev winner (COST=10)", bars4, hold4, 10.0, 60, 15, ["0.0001", "0.01", "1", "10"]),
        ("second regime shift with higher cost (COST=30)", bars5, hold5, 30.0, 45, 12, ["0.0005", "0.05", "5"]),
    ]

    outputs = []
    for index, (label, bars, holdout, cost_bps, train_size, test_size, alpha_strs) in enumerate(cases):
        lines = check(ctx, index, label, bars, bars, holdout, cost_bps, train_size, test_size, alpha_strs)
        outputs.append(lines)

    _check_leak(ctx, "case0", bars0, hold0, 10.0, 25, 10, ["0.01", "0.1", "1"], outputs[0])
    _check_leak(ctx, "regime", bars4, hold4, 10.0, 60, 15, ["0.0001", "0.01", "1", "10"], outputs[4])

    btc_csv, btc_floats = load_binance_bars()
    check(
        ctx,
        "btcusdt",
        "real Binance BTCUSDT 1d klines 2021-01 to 2023-12 (HOLDOUT=2023-01-01, COST=10)",
        btc_csv,
        btc_floats,
        "2023-01-01",
        10.0,
        180,
        30,
        ["0.001", "0.01", "0.1", "1", "10"],
    )
