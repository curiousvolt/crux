"""Stage 11: linear-model. `ridge TRAIN TEST ALPHA` compared against scikit-learn Ridge."""
import re

from crux_test import Fail

LINE_RE = re.compile(r"-?\d+\.\d{6}")
TOL = 0.0001


def cut_lines(lines, limit=14):
    lines = list(lines)
    text = "\n".join(lines[:limit])
    if len(lines) > limit:
        text += f"\n... ({len(lines)} lines in total)"
    return text if lines else "(nothing)"


def format_train_csv(xs, ys):
    k = len(xs[0])
    header = ",".join([f"f{j + 1}" for j in range(k)] + ["y"])
    rows = [header]
    for x, y in zip(xs, ys):
        rows.append(",".join([f"{v:.6f}" for v in x] + [f"{y:.6f}"]))
    return "\n".join(rows) + "\n"


def format_test_csv(xs, k):
    header = ",".join(f"f{j + 1}" for j in range(k))
    rows = [header]
    for x in xs:
        rows.append(",".join(f"{v:.6f}" for v in x))
    return "\n".join(rows) + "\n"


def round_matrix(xs):
    return [[float(f"{v:.6f}") for v in row] for row in xs]


def round_vector(ys):
    return [float(f"{v:.6f}") for v in ys]


def check(ctx, ridge_cls, index, label, train_xs, train_ys, test_xs, alpha):
    k = len(train_xs[0])
    rx_train = round_matrix(train_xs)
    ry_train = round_vector(train_ys)
    rx_test = round_matrix(test_xs)

    train_path = ctx.write(f"train_{index}.csv", format_train_csv(rx_train, ry_train).encode("utf-8"))
    test_path = ctx.write(f"test_{index}.csv", format_test_csv(rx_test, k).encode("utf-8"))
    alpha_arg = f"{alpha:g}"
    ran = f"ridge {train_path.name} {test_path.name} {alpha_arg}"
    res = ctx.run("ridge", train_path, test_path, alpha_arg, about=label)
    lines = res.lines()

    if not rx_test:
        if lines:
            raise Fail(
                f"`{ran}` printed {len(lines)} lines for {label}, expected nothing.",
                "(nothing)",
                cut_lines(lines),
            )
        return

    model = ridge_cls(alpha=alpha, solver="cholesky")
    model.fit(rx_train, ry_train)
    want = [float(v) for v in model.predict(rx_test)]
    want_lines = [f"{v:.6f}" for v in want]

    if len(lines) != len(want):
        raise Fail(
            f"`{ran}` printed {len(lines)} lines for {label}, expected {len(want)}.",
            cut_lines(want_lines),
            cut_lines(lines),
        )

    for line_no, line in enumerate(lines, 1):
        if not LINE_RE.fullmatch(line):
            raise Fail(
                f"`{ran}` printed a line in the wrong format for {label} "
                f"(line {line_no}: {line[:80]!r}).",
                "one prediction per line with 6 decimal places",
                cut_lines(lines),
            )

    for line_no, (line, want_val) in enumerate(zip(lines, want), 1):
        got_val = float(line)
        if abs(got_val - want_val) > TOL:
            hint = ""
            if alpha > 0.0:
                ols = ridge_cls(alpha=0.0, solver="cholesky").fit(rx_train, ry_train)
                ols_val = float(ols.predict([rx_test[line_no - 1]])[0])
                if abs(got_val - ols_val) <= TOL:
                    hint = " The coefficients do not shrink the way ridge with this ALPHA does."
                else:
                    no_int = ridge_cls(alpha=alpha, fit_intercept=False, solver="cholesky").fit(rx_train, ry_train)
                    no_int_val = float(no_int.predict([rx_test[line_no - 1]])[0])
                    if abs(got_val - no_int_val) <= TOL:
                        hint = " The predictions are not shifted by the intercept."
            raise Fail(
                f"`{ran}` printed {got_val:.6f} on line {line_no} for {label}, "
                f"expected {want_val:.6f} (tolerance {TOL}).{hint}",
                cut_lines(want_lines),
                cut_lines(lines),
            )


def make_dataset(rng, n_train, n_test, k, offsets, intercept, weights, noise_scale):
    def sample_row():
        return [offsets[j] + rng.gauss(0.0, 1.5) for j in range(k)]

    train_xs = [sample_row() for _ in range(n_train)]
    train_ys = [
        intercept + sum(w * v for w, v in zip(weights, row)) + rng.gauss(0.0, noise_scale)
        for row in train_xs
    ]
    test_xs = [sample_row() for _ in range(n_test)]
    return train_xs, train_ys, test_xs


def run(ctx):
    try:
        from sklearn.linear_model import Ridge
    except ImportError:
        raise RuntimeError(
            "scikit-learn is required for stage 11 tests. "
            "Run: pip install -r courses/backtester/requirements.txt"
        ) from None

    rng = ctx.rng

    worked_train_x = [[1.0], [2.0], [3.0]]
    worked_train_y = [2.0, 3.0, 7.0]
    worked_test_x = [[1.0], [2.0], [4.0]]

    cases = [
        ("the worked example (1 feature, alpha=2)", worked_train_x, worked_train_y, worked_test_x, 2.0),
        ("an empty TEST CSV (prints nothing)", worked_train_x, worked_train_y, [], 1.0),
    ]

    xs, ys, tx = make_dataset(rng, 40, 15, 3, [2.0, -3.0, 1.5], 50.0, [1.5, -2.0, 0.7], 0.5)
    cases.append(("alpha=0 (OLS equivalence, 3 features, intercept ~50)", xs, ys, tx, 0.0))

    xs, ys, tx = make_dataset(rng, 50, 20, 2, [10.0, -5.0], 100.0, [3.0, -1.5], 1.0)
    cases.append(("large alpha=100 with shifted features and intercept ~100", xs, ys, tx, 100.0))

    xs, ys, tx = make_dataset(rng, 40, 12, 2, [0.5, -0.5], -12.0, [2.2, 1.1], 0.8)
    cases.append(("small alpha=0.01 (2 features)", xs, ys, tx, 0.01))

    xs, ys, tx = make_dataset(rng, 100, 25, 5, [1.0, -2.0, 0.0, 3.0, -1.0], 25.0, [0.8, -1.2, 2.0, 0.4, -0.9], 1.2)
    cases.append(("5 features, 100 rows, alpha=12.5", xs, ys, tx, 12.5))

    random_specs = [
        (30, 10, 1, 0.25),
        (60, 20, 4, 3.0),
        (80, 20, 6, 50.0),
        (120, 30, 3, 500.0),
    ]
    for i, (n_tr, n_te, k, alpha) in enumerate(random_specs, 1):
        offsets = [rng.uniform(-8.0, 8.0) for _ in range(k)]
        intercept = rng.uniform(-60.0, 60.0)
        weights = [rng.uniform(-3.0, 3.0) for _ in range(k)]
        xs, ys, tx = make_dataset(rng, n_tr, n_te, k, offsets, intercept, weights, rng.uniform(0.3, 2.0))
        cases.append((f"random case {i} (n={n_tr}, k={k}, alpha={alpha:g})", xs, ys, tx, alpha))

    for index, (label, train_xs, train_ys, test_xs, alpha) in enumerate(cases):
        check(ctx, Ridge, index, label, train_xs, train_ys, test_xs, alpha)
