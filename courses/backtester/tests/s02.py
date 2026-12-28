"""Stage 2: metrics. `metrics IN` prints total_return, volatility, sharpe, max_drawdown."""
import math
import re
import statistics

from crux_test import Fail

KEYS = ["total_return", "volatility", "sharpe", "max_drawdown"]
LINE_RE = re.compile(r"(total_return|volatility|sharpe|max_drawdown) (-?\d+\.\d{6})")
TOL = 0.000002
ZERO_STD = 1e-12


def cut_lines(lines):
    return "\n".join(lines) if lines else "(nothing)"


def expected_metrics(equities):
    total_return = equities[-1] / equities[0] - 1.0
    returns = [(equities[i] - equities[i - 1]) / equities[i - 1] for i in range(1, len(equities))]
    mean = statistics.mean(returns)
    std = statistics.stdev(returns)  # ddof=1
    scale = math.sqrt(252.0)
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
        dd = (peak - value) / peak
        if dd > max_dd:
            max_dd = dd
    return {
        "total_return": total_return,
        "volatility": volatility,
        "sharpe": sharpe,
        "max_drawdown": max_dd,
    }


def format_expected(values):
    return [f"{k} {values[k]:.6f}" for k in KEYS]


def check(ctx, index, label, text_values):
    content = "\n".join(text_values) + "\n"
    path = ctx.write(f"equity_{index}.txt", content.encode("utf-8"))
    ran = f"metrics {path.name}"
    res = ctx.run("metrics", path, about=label)
    lines = res.lines()
    equities = [float(s) for s in text_values]
    want = expected_metrics(equities)
    want_lines = format_expected(want)

    if len(lines) != 4:
        raise Fail(
            f"`{ran}` printed {len(lines)} lines for {label}, but exactly 4 lines were expected.",
            cut_lines(want_lines),
            cut_lines(lines),
        )

    got = {}
    for line_no, (line, expected_key) in enumerate(zip(lines, KEYS), 1):
        match = LINE_RE.fullmatch(line)
        if not match:
            raise Fail(
                f"`{ran}` printed a line in the wrong format for {label} "
                f"(line {line_no}: {line[:80]!r}).",
                f"{expected_key} X (6 decimal places)",
                cut_lines(lines),
            )
        key, val_s = match.groups()
        if key != expected_key:
            raise Fail(
                f"`{ran}` printed `{key}` on line {line_no} for {label}, but `{expected_key}` was expected.",
                cut_lines(want_lines),
                cut_lines(lines),
            )
        got[key] = float(val_s)

    for key in KEYS:
        if abs(got[key] - want[key]) <= TOL:
            continue
        hint = ""
        if key == "max_drawdown" and abs(got[key] + want[key]) <= TOL and want[key] > 0:
            hint = " The value has the right size but the opposite sign."
        elif key == "volatility" and want[key] > 0:
            n = len(equities) - 1
            if abs(got[key] - want[key] * math.sqrt((n - 1) / n)) <= 0.0001:
                hint = " The value is too small by a factor of sqrt((n - 1) / n), where n is the number of returns."
            elif abs(got[key] - want[key] / math.sqrt(252.0)) <= 0.0001:
                hint = " The value is sqrt(252) times too small."
            elif abs(got[key] - want[key] * math.sqrt(252.0)) <= 0.0001:
                hint = " The value is sqrt(252) times too large."
        elif key == "sharpe" and want[key] != 0:
            if abs(got[key] - want[key] / math.sqrt(252.0)) <= 0.0001:
                hint = " The value is sqrt(252) times too small."
        raise Fail(
            f"`{ran}` returned the wrong `{key}` for {label}: "
            f"expected {want[key]:.6f}, got {got[key]:.6f}.{hint}",
            cut_lines(want_lines),
            cut_lines(lines),
        )


def gen_equity(rng, n, start, low_r, high_r, digits=6):
    value = start
    out = [f"{value:.{digits}f}"]
    for _ in range(n - 1):
        ret = rng.uniform(low_r, high_r)
        value = value * (1.0 + ret)
        out.append(f"{value:.{digits}f}")
    return out


def run(ctx):
    rng = ctx.rng
    cases = [
        ("the worked example [100, 110, 99, 108.9]", ["100", "110", "99", "108.9"]),
        ("the minimum 3-line input [100, 110, 99]", ["100", "110", "99"]),
        ("flat equity [100, 100, 100, 100]", ["100", "100", "100", "100"]),
        ("constant 10% growth (std is floating-point noise < 1e-12)", ["100", "110", "121", "133.1", "146.41"]),
        ("constant 10% decline (std < 1e-12)", ["100", "90", "81", "72.9"]),
        ("tiny constant daily gain (std < 1e-12)", [repr(100.0 * (1.0001 ** i)) for i in range(12)]),
        ("earlier smaller-dollar dip with larger percentage drawdown", ["100", "50", "1000", "700"]),
        ("unrecovered drawdown at the end", ["100", "120", "60"]),
        ("drop then recovery above initial peak", ["100", "60", "120", "110"]),
        ("very small positive equity values", ["0.001", "0.0012", "0.0009", "0.0015"]),
        ("random 3-point curve", gen_equity(rng, 3, rng.uniform(50, 500), -0.08, 0.08)),
        ("random 20-point curve", gen_equity(rng, 20, rng.uniform(100, 5000), -0.05, 0.06)),
        ("random 60-point losing curve", gen_equity(rng, 60, rng.uniform(500, 10000), -0.05, 0.03)),
        ("random 252-point curve (one trading year)", gen_equity(rng, 252, rng.uniform(1000, 10000), -0.03, 0.035)),
        ("random 500-point curve", gen_equity(rng, 500, rng.uniform(100, 2000), -0.04, 0.042)),
    ]
    # Invariant first: returns, Sharpe, volatility and drawdown are all relative, so scaling every equity value
    # by the same positive factor must not change any of the four printed numbers.
    for index, (label, values) in enumerate(cases[:1] + cases[9:10] + cases[13:14]):
        check_scale_invariance(ctx, index, label, values)

    for index, (label, values) in enumerate(cases):
        check(ctx, index, label, values)


def check_scale_invariance(ctx, index, label, values):
    scale = 3.7
    base_path = ctx.write(f"scale_base_{index}.txt", ("\n".join(values) + "\n").encode("utf-8"))
    scaled_values = [repr(float(v) * scale) for v in values]
    scaled_path = ctx.write(f"scale_scaled_{index}.txt", ("\n".join(scaled_values) + "\n").encode("utf-8"))
    base_lines = ctx.run("metrics", base_path, about=f"{label} (scale check, original)").lines()
    scaled_lines = ctx.run("metrics", scaled_path, about=f"{label} (scale check, scaled)").lines()
    if len(base_lines) != 4 or len(scaled_lines) != 4:
        return  # the format check in check() reports these problems with a clearer message
    for base_line, scaled_line in zip(base_lines, scaled_lines):
        key = base_line.split()[0]
        base_v = float(base_line.split()[1])
        scaled_v = float(scaled_line.split()[1])
        if abs(base_v - scaled_v) > TOL:
            raise Fail(
                f"`metrics` gives a different `{key}` when every equity value is multiplied by {scale} "
                f"for {label}: {base_v:.6f} before, {scaled_v:.6f} after.",
                f"{key} {base_v:.6f} in both runs",
                f"{key} {scaled_v:.6f} after scaling",
            )
