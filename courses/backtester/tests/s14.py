"""Stage 14: deflated-sharpe. `dsr RETURNS` computes the Deflated Sharpe Ratio."""
import math
import re
import statistics

from crux_test import Fail

EULER_GAMMA = 0.5772156649015329
NORM = statistics.NormalDist()
TOL = 0.000002

PATTERNS = [
    ("trials", re.compile(r"trials (\d+)")),
    ("best", re.compile(r"best (\d+)")),
    ("sharpe", re.compile(r"sharpe (-?\d+\.\d{6})")),
    ("threshold", re.compile(r"threshold (\d+\.\d{6})")),
    ("dsr", re.compile(r"dsr (\d+\.\d{6})")),
]


def format_returns(trials):
    return "\n".join(" ".join(f"{x:.6f}" for x in row) for row in trials) + "\n"


def expected_dsr(trials):
    n_trials = len(trials)
    t_len = len(trials[0])
    srs = []
    for row in trials:
        mean = sum(row) / t_len
        var = sum((x - mean) ** 2 for x in row) / (t_len - 1)
        srs.append(mean / math.sqrt(var))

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
    z_stat = (best_sr - sr0) * math.sqrt(t_len - 1) / math.sqrt(denom_sq)
    dsr = NORM.cdf(z_stat)
    return n_trials, best_idx, best_sr, sr0, dsr, denom_sq


def check(ctx, index, label, trials):
    rounded = [[float(f"{x:.6f}") for x in row] for row in trials]
    path = ctx.write(f"returns_{index}.txt", format_returns(rounded).encode("utf-8"))
    ran = f"dsr {path.name}"
    res = ctx.run("dsr", path, about=label)
    lines = res.lines()

    want_n, want_best, want_sr, want_sr0, want_dsr, denom_sq = expected_dsr(rounded)
    if denom_sq <= 0.0:
        raise RuntimeError(f"internal test error: non-positive denominator ({denom_sq}) in {label}")

    want_lines = [
        f"trials {want_n}",
        f"best {want_best}",
        f"sharpe {want_sr:.6f}",
        f"threshold {want_sr0:.6f}",
        f"dsr {want_dsr:.6f}",
    ]

    if len(lines) != 5:
        raise Fail(
            f"`{ran}` printed {len(lines)} lines for {label}, expected 5.",
            "\n".join(want_lines),
            "\n".join(lines) if lines else "(nothing)",
        )

    parsed = {}
    for line_no, (line, (key, pattern)) in enumerate(zip(lines, PATTERNS), 1):
        match = pattern.fullmatch(line)
        if not match:
            raise Fail(
                f"`{ran}` printed line {line_no} in the wrong format for {label}: {line[:80]!r}.",
                want_lines[line_no - 1],
                line,
            )
        parsed[key] = match.group(1)

    if int(parsed["trials"]) != want_n:
        raise Fail(
            f"`{ran}` printed trials {parsed['trials']} for {label}, expected {want_n}.",
            want_lines[0],
            lines[0],
        )
    if int(parsed["best"]) != want_best:
        raise Fail(
            f"`{ran}` printed best {parsed['best']} for {label}, expected {want_best} "
            "(0-based line index, first on a tie).",
            want_lines[1],
            lines[1],
        )

    got_sr = float(parsed["sharpe"])
    got_sr0 = float(parsed["threshold"])
    got_dsr = float(parsed["dsr"])

    if abs(got_sr - want_sr) > TOL:
        hint = ""
        t_len = len(rounded[0])
        pop_sr = want_sr * math.sqrt(t_len / (t_len - 1))
        if abs(got_sr - pop_sr) <= TOL:
            hint = " The trial standard deviation does not match the sample version."
        raise Fail(
            f"`{ran}` printed sharpe {got_sr:.6f} for {label}, expected {want_sr:.6f}.{hint}",
            want_lines[2],
            lines[2],
        )
    if abs(got_sr0 - want_sr0) > TOL:
        hint = ""
        if want_sr0 > 0.0 and abs(got_sr0) <= TOL:
            hint = " The threshold is 0 where a penalty for many trials is expected."
        raise Fail(
            f"`{ran}` printed threshold {got_sr0:.6f} for {label}, expected {want_sr0:.6f}.{hint}",
            want_lines[3],
            lines[3],
        )
    if abs(got_dsr - want_dsr) > TOL:
        hint = ""
        best_r = rounded[want_best]
        t_len = len(best_r)
        mu = sum(best_r) / t_len
        m2 = sum((x - mu) ** 2 for x in best_r) / t_len
        m3 = sum((x - mu) ** 3 for x in best_r) / t_len
        m4 = sum((x - mu) ** 4 for x in best_r) / t_len
        skew = m3 / (m2 ** 1.5)
        excess_kurt = m4 / (m2 ** 2) - 3.0
        bad_denom = 1.0 - skew * want_sr + 0.25 * (excess_kurt - 1.0) * (want_sr ** 2)
        if bad_denom > 0.0:
            bad_dsr = NORM.cdf((want_sr - want_sr0) * math.sqrt(t_len - 1) / math.sqrt(bad_denom))
            if abs(got_dsr - bad_dsr) <= TOL:
                hint = " The denominator uses a kurtosis that is 3 lower than the raw value."
        raise Fail(
            f"`{ran}` printed dsr {got_dsr:.6f} for {label}, expected {want_dsr:.6f}.{hint}",
            want_lines[4],
            lines[4],
        )


def make_random_trials(rng, n_trials, t_len, drift_range=(-0.002, 0.004), scale=0.015):
    while True:
        trials = []
        for _ in range(n_trials):
            drift = rng.uniform(*drift_range)
            row = [drift + rng.gauss(0.0, scale) for _ in range(t_len)]
            trials.append(row)
        rounded = [[float(f"{x:.6f}") for x in row] for row in trials]
        _, _, _, _, _, denom_sq = expected_dsr(rounded)
        if denom_sq > 0.05:
            return rounded


def run(ctx):
    rng = ctx.rng

    worked_trials = [
        [0.0, 0.0, 1.0, 4.0],
        [-2.0, 0.0, 0.0, 3.0],
    ]

    tie_trials = [
        [0.25, 0.5, 0.25, 0.5, 0.25, 0.5],
        [-0.25, 0.25, -0.25, 0.25, 0.0, 0.0],
        [0.5, 1.0, 0.5, 1.0, 0.5, 1.0],
    ]

    all_equal_sr = [
        [1.0, 2.0, 1.0, 2.0, 1.0, 2.0],
        [2.0, 4.0, 2.0, 4.0, 2.0, 4.0],
    ]

    fat_tail_trials = [
        [0.001, -0.002, 0.002, 0.003, -0.001, 0.002, 0.001, -0.003, 0.002, 0.001, -0.002, 0.045, -0.030, 0.002, 0.001],
        [0.000, 0.001, -0.002, 0.001, -0.001, 0.000, 0.002, -0.001, -0.002, 0.001, 0.000, 0.001, -0.001, 0.000, 0.001],
        [-0.003, 0.002, -0.001, 0.000, -0.002, 0.001, -0.001, 0.002, -0.003, 0.000, 0.001, -0.002, 0.001, -0.001, 0.000],
    ]

    small_t_trials = [
        [0.01, 0.03, 0.02],
        [-0.02, 0.01, 0.00],
        [0.00, 0.02, 0.01],
        [0.02, 0.02, -0.01],
    ]

    cases = [
        ("a small example (N=2, T=4)", worked_trials),
        ("tie on highest SR (3 trials, indices 0 and 2 tied -> best must be 0)", tie_trials),
        ("identical SR across all trials (V=0, threshold=0)", all_equal_sr),
        ("fat-tailed skewed returns (N=3, T=15)", fat_tail_trials),
        ("short series (N=4, T=3, tests ddof=1 vs ddof=0)", small_t_trials),
        ("many trials (N=25, T=60, high multiple-testing penalty)", make_random_trials(rng, 25, 60)),
        ("random case 1 (N=5, T=12)", make_random_trials(rng, 5, 12)),
        ("random case 2 (N=10, T=24)", make_random_trials(rng, 10, 24)),
        ("random case 3 (N=30, T=50)", make_random_trials(rng, 30, 50)),
    ]
    for index, (label, trials) in enumerate(cases):
        check(ctx, index, label, trials)
        check_invariants(ctx, index, label, trials)


def printed_dsr(ctx, index, label, trials, tag):
    rounded = [[float(f"{x:.6f}") for x in row] for row in trials]
    path = ctx.write(f"inv_{tag}_{index}.txt", format_returns(rounded).encode("utf-8"))
    lines = ctx.run("dsr", path, about=f"{label} ({tag})").lines()
    if len(lines) != 5 or not lines[4].startswith("dsr "):
        return None  # the format check in check() reports this with a clearer message
    return float(lines[4].split()[1])


def check_invariants(ctx, index, label, trials):
    # The DSR is a probability, so it must lie in [0, 1].
    value = printed_dsr(ctx, index, label, trials, "base")
    if value is None:
        return
    if not (-1e-6 <= value <= 1.0 + 1e-6):
        raise Fail(
            f"`dsr` printed a dsr of {value:.6f} for {label}, which is outside the range 0 to 1 "
            f"of a probability.",
            "dsr between 0.000000 and 1.000000",
            f"dsr {value:.6f}",
        )
    # Repeating the same trials adds more trials to the search without changing their spread or the
    # best Sharpe ratio, so the expected maximum rises and the DSR must not rise.
    doubled = printed_dsr(ctx, index, label, trials + trials, "doubled")
    if doubled is None:
        return
    if doubled > value + 1e-6:
        raise Fail(
            f"`dsr` gave a higher dsr ({doubled:.6f}) for {label} after every trial was listed twice "
            f"than before ({value:.6f}). More trials must never make the best strategy look more significant.",
            f"dsr <= {value:.6f} when the same trials are repeated",
            f"dsr {doubled:.6f}",
        )
