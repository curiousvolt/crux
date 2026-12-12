"""Stage 5: fit. `fit RECORDS` prints eP, eC and eKV (least squares, no constant term).

Self-contained: it needs only crux_test and the standard library. Expected answers are
worked out here with exact arithmetic, never read from a file. Built from shared pieces; edit with care.
"""
import json
import math
import re
from collections import Counter
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

from crux_test import Fail

# ---------------------------------------------------------------- helpers shared by the stage tests

NUM = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d{1,3})?"


def fmt(x):
    """A number as plain text, never in exponent form, without a useless .0"""
    if isinstance(x, bool):
        return str(x)
    if isinstance(x, Fraction):
        x = float(x)
    if isinstance(x, int):
        return str(x)
    if x != x or x in (math.inf, -math.inf):
        return str(x)
    if x == int(x) and abs(x) < 1e15:
        return str(int(x))
    s = f"{x:.10g}"
    if "e" in s or "E" in s:
        s = format(Decimal(s), "f")
    return s


def cut_lines(lines, limit=12):
    lines = list(lines)
    text = "\n".join(lines[:limit])
    if len(lines) > limit:
        text += f"\n... ({len(lines)} lines in total)"
    return text if lines else "(nothing)"


def put(ctx, stem, text, ext=".txt"):
    """Write a text file with a name that does not exist yet. Returns the path."""
    n = 0
    while (ctx.tmp / f"{stem}{n}{ext}").exists():
        n += 1
    return ctx.write(f"{stem}{n}{ext}", text.encode("utf-8"))


def put_json(ctx, stem, obj):
    return put(ctx, stem, json.dumps(obj), ".json")


def inline(text, limit=5):
    """The content of a small text file, for a sentence."""
    rows = text.replace("\r", "").split("\n")
    while rows and not rows[-1].strip():
        rows.pop()
    if not rows:
        return "an empty file"
    shown = ", ".join(f"`{r}`" for r in rows[:limit])
    if len(rows) > limit:
        return f"a file of {len(rows)} lines, starting {shown}"
    return ("the line " if len(rows) == 1 else "the lines ") + shown


def go(ctx, args, about):
    """Run the learner's program. Returns (what was run, Result). Nonzero exit is a Fail."""
    args = [str(a) for a in args]
    ran = " ".join([args[0]] + [Path(a).name for a in args[1:]])
    return ran, ctx.run(*args, about=about)


def close(got, want, rel=1e-6, floor=1e-9):
    return abs(got - want) <= max(rel * abs(want), floor)


def parse_rows(res, ran, kinds, form, label, count=None):
    """Check every output line against the form first. kinds: n = number, w = word.
    Returns (lines, rows). Bad output is a Fail, never another error."""
    lines = res.lines()
    pats = {"n": "(" + NUM + ")", "w": r"(\S+)"}
    pattern = " ".join(pats[k] for k in kinds)
    rows = []
    for number, line in enumerate(lines, 1):
        m = re.fullmatch(pattern, line)
        if not m:
            raise Fail(f"`{ran}` printed a line that is not in the form `{form}` (line {number}: {line[:60]!r}) "
                       f"for {label}. Numbers must be plain numbers, with one space between items.",
                       f"every line looks like: {form}", cut_lines(lines))
        row = []
        for k, g in zip(kinds, m.groups()):
            if k == "n":
                v = float(g)
                if not math.isfinite(v):
                    raise Fail(f"`{ran}` printed a number that is too large to be real (line {number}: {line[:60]!r}) "
                               f"for {label}.", f"every line looks like: {form}", cut_lines(lines))
                row.append(v)
            else:
                row.append(g)
        rows.append(row)
    if count is not None and len(rows) != count:
        raise Fail(f"`{ran}` printed {len(rows)} line{'s' if len(rows) != 1 else ''} for {label} "
                   f"but {count} {'were' if count != 1 else 'was'} expected.", f"{count} lines of: {form}",
                   cut_lines(lines))
    return lines, rows


def parse_named(res, ran, names, label, form=None):
    """Output must be exactly one `name number` line per name, in this order."""
    lines = res.lines()
    form = form or "\n".join(f"{n} NUMBER" for n in names)
    if len(lines) != len(names):
        raise Fail(f"`{ran}` should print {len(names)} lines ({', '.join(names)}, in this order) for {label}, "
                   f"but it printed {len(lines)}.", form, cut_lines(lines))
    got = {}
    for number, (name, line) in enumerate(zip(names, lines), 1):
        m = re.fullmatch(re.escape(name) + " (" + NUM + ")", line)
        if not m:
            raise Fail(f"Line {number} printed by `{ran}` for {label} should look like `{name} NUMBER` "
                       f"but is {line[:60]!r}.", form, cut_lines(lines))
        v = float(m.group(1))
        if not math.isfinite(v):
            raise Fail(f"Line {number} printed by `{ran}` for {label} is not a usable number: {line[:60]!r}.",
                       form, cut_lines(lines))
        got[name] = v
    return got


def hint_for(got, alts):
    for value, text in alts:
        if close(got, value):
            return " " + text
    return ""


def check_named(res, ran, want, label, alts=None, rel=1e-6, floor=1e-9, tight=()):
    """want: dict name -> number, in output order. alts: name -> [(wrong value, explanation)]."""
    names = list(want)
    got = parse_named(res, ran, names, label)
    wanted = "\n".join(f"{n} {fmt(want[n])}" for n in names)
    printed = cut_lines(res.lines())
    for n in names:
        r = 1e-12 if n in tight else rel
        if not close(got[n], want[n], r, floor):
            extra = hint_for(got[n], (alts or {}).get(n, []))
            raise Fail(f"`{ran}` printed `{n} {fmt(got[n])}` for {label}, but `{n}` should be {fmt(want[n])}.{extra}",
                       wanted, printed)
    return got


def fr(text):
    return Fraction(str(text))


# ---------------------------------------------------------------- the models, written from the contract


def K_of(P, C):
    return P * C + C * C / 2


def loop_pc(prompt, steps, step_t, tool_t, answer):
    calls = [(prompt + j * (step_t + tool_t), step_t) for j in range(steps)]
    calls.append((prompt + steps * (step_t + tool_t), answer))
    return calls


def grow_split(conv):
    out = []
    prev = None
    for P, C in conv:
        out.append((P, 0, C) if prev is None else (P - prev, prev, C))
        prev = P
    return out


def shape_pc(s, prompt=None, answer=None):
    return loop_pc(s["prompt"] if prompt is None else prompt, s["steps"], s["step_tokens"], s["tool_tokens"],
                   s["answer_tokens"] if answer is None else answer)


def design_split(d, s):
    top = d["topology"]
    out = []
    n = d.get("agents")
    r = d.get("rounds")
    m = d.get("message")
    if top == "single":
        out += grow_split(shape_pc(s))
    elif top == "parallel":
        for _ in range(n):
            out += grow_split(shape_pc(s))
        out.append((s["prompt"] + n * s["answer_tokens"], 0, s["answer_tokens"]))
    elif top == "manager":
        conv = []
        pm = s["prompt"]
        for _ in range(r):
            conv.append((pm, n * m))
            for _ in range(n):
                out += grow_split(shape_pc(s, prompt=s["prompt"] + m))
            pm += n * m + n * s["answer_tokens"]
        conv.append((pm, s["answer_tokens"]))
        out += grow_split(conv)
    elif top == "debate":
        for _ in range(n):
            conv = shape_pc(s, answer=m)
            last = conv[-1][0]
            for _ in range(r):
                last += n * m
                conv.append((last, m))
            out += grow_split(conv)
        out.append((s["prompt"] + n * m, 0, s["answer_tokens"]))
    else:
        raise ValueError(top)
    return out


def split_parts(rates, calls, factor=1):
    prefill = sum(rates["eP_new"] * a + rates["eP_hit"] * b for a, b, c in calls)
    decode = sum(rates["eC"] * c for a, b, c in calls) * factor
    context = sum(rates["eKV"] * K_of(a + b, c) for a, b, c in calls)
    return prefill, decode, context


def rand_shape(rng, steps=None):
    return {"prompt": rng.randrange(300, 4000),
            "steps": rng.randrange(1, 7) if steps is None else steps,
            "step_tokens": rng.randrange(40, 300),
            "tool_tokens": rng.randrange(100, 900),
            "answer_tokens": rng.randrange(310, 700)}


def shape_text(s):
    return json.dumps(s)


def rand_rates(rng):
    new = round(0.042 * rng.uniform(0.5, 2), 4)
    return {"eP_new": new, "eP_hit": round(new * rng.uniform(0.05, 0.4), 5),
            "eC": round(5.375 * rng.uniform(0.5, 2), 3), "eKV": float(f"{1.7e-5 * rng.uniform(0.5, 3):.3g}")}


def rand_coeffs(rng):
    return {"eP": float(f"{0.016 * rng.uniform(0.4, 2.5):.3g}"), "eC": float(f"{5.375 * rng.uniform(0.4, 2.5):.4g}"),
            "eKV": float(f"{1.7e-5 * rng.uniform(0.5, 3):.3g}")}


def rand_table(rng, sizes=None):
    sizes = sizes or sorted(rng.sample([2, 3, 4, 6, 8, 12, 16, 32], rng.randrange(2, 5)) + [1])
    base = round(5.375 * rng.uniform(0.6, 1.6), 3)
    rows = [(1, base)]
    cur = base
    for b in sizes:
        if b == 1:
            continue
        cur = round(cur * rng.uniform(0.55, 0.9), 3)
        rows.append((b, cur))
    rng.shuffle(rows)
    return rows


def table_text(rows):
    return "\n".join(f"{b} {fmt(e)}" for b, e in rows) + "\n"


def plain(rows_text_values):
    return rows_text_values


def go_nocheck(ctx, args, about):
    """Like go, but a nonzero exit code is returned, not a Fail."""
    args = [str(a) for a in args]
    ran = " ".join([args[0]] + [Path(a).name for a in args[1:]])
    return ran, ctx.run(*args, check=False, about=about)


def ls_solve(cols, ys, exact=True):
    """Least squares through the normal equations. exact=True uses Fractions (checked), else floats."""
    n = len(cols)
    A = [[sum(a * b for a, b in zip(ci, cj)) for cj in cols] for ci in cols]
    b = [sum(a * y for a, y in zip(ci, ys)) for ci in cols]
    M = [A[i][:] + [b[i]] for i in range(n)]
    for i in range(n):
        piv = max(range(i, n), key=lambda r: abs(M[r][i]))
        if M[piv][i] == 0:
            return None
        M[i], M[piv] = M[piv], M[i]
        for r in range(n):
            if r != i and M[r][i] != 0:
                f = M[r][i] / M[i][i]
                M[r] = [x - f * y for x, y in zip(M[r], M[i])]
    x = [M[i][n] / M[i][i] for i in range(n)]
    if exact:
        for i in range(n):  # the answer must satisfy every normal equation exactly
            assert sum(A[i][j] * x[j] for j in range(n)) == b[i]
    return x


def cramer3(cols, ys):
    A = [[sum(a * b for a, b in zip(ci, cj)) for cj in cols] for ci in cols]
    b = [sum(a * y for a, y in zip(ci, ys)) for ci in cols]

    def det(m):
        return (m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1]) - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
                + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]))

    d = det(A)
    out = []
    for i in range(3):
        m = [row[:] for row in A]
        for r in range(3):
            m[r][i] = b[r]
        out.append(det(m) / d)
    return out


def rel_diff(a, b):
    return max(abs(float(x) - float(y)) / abs(float(y)) for x, y in zip(a, b))


def make_records(rng, n, scale=1.0, noise=0.004):
    """n tasks of several calls each, rates planted, noise added. Retries until the problem is well posed:
    the exact answer is rational (Fractions), a plain float solve agrees with it to 1e-7, and the wrong
    fits (a constant term, K ignored) are clearly different from it."""
    for _ in range(500):
        eP = 0.016 * scale * rng.uniform(0.4, 2.5)
        eC = 5.375 * scale * rng.uniform(0.4, 2.5)
        eKV = 1.7e-5 * scale * rng.uniform(1, 4)
        rows = []
        for _ in range(n):
            P = C = K = 0
            for _ in range(rng.randint(1, 8)):
                p = int(math.exp(rng.uniform(math.log(50), math.log(30000)))); c = int(math.exp(rng.uniform(math.log(5), math.log(3000))))
                P, C, K = P + p, C + c, K + K_of(p, c)
            E = (eP * P + eC * C + eKV * K) * (1 + rng.gauss(0, noise))
            rows.append((P, C, K, f"{E:.4f}"))
        cols = [[fr(fmt(r[i])) for r in rows] for i in range(3)]
        ys = [fr(r[3]) for r in rows]
        x = ls_solve(cols, ys)
        if x is None:
            continue
        fl = [[float(v) for v in c] for c in cols]
        fy = [float(v) for v in ys]
        if rel_diff(ls_solve(fl, fy, exact=False), x) > 1e-7 or rel_diff(cramer3(fl, fy), x) > 1e-7:
            continue
        if min(abs(v) for v in x) == 0:
            continue
        if n >= 6:
            with_const = ls_solve(cols + [[Fraction(1)] * n], ys)
            if with_const is None or rel_diff(with_const[:3], x) < 5e-3:
                continue
        no_k = ls_solve(cols[:2], ys)
        if no_k is None or rel_diff(no_k, x[:2]) < 1e-3:
            continue
        planted=(eP,eC,eKV)
        return rows, x
    raise RuntimeError("no well-posed fit found")


def run(ctx):
    rng = ctx.rng
    tiny = [(1, 0, 2, "4"), (0, 1, 1, "4"), (2, 1, 0, "7"), (1, 1, 1, "6")]
    cases = [("the tiny example: the four rows are made with eP=2, eC=3, eKV=1, for example the row `2 1 0 7` "
              "is 2*2 + 3*1 + 1*0 = 7", tiny, [Fraction(2), Fraction(3), Fraction(1)])]
    for label, n, scale in [("3 tasks (exactly as many as the unknowns)", 3, 1.0), ("10 tasks", 10, 1.0),
                            ("12 tasks with smaller rates", 12, 0.3), ("40 tasks", 40, 1.0),
                            ("7 tasks with larger rates", 7, 3.0)]:
        rows, x = make_records(rng, n, scale)
        cases.append((label, rows, x))
    for label, rows, x in cases:
        text = "\n".join(f"{fmt(P)} {fmt(C)} {fmt(K)} {E}" for P, C, K, E in rows) + "\n"
        path = put(ctx, "records", text)
        label = f"RECORDS: {inline(text, 6)} ({label})"
        ran, res = go(ctx, ["fit", path], label)
        want = dict(zip(["eP", "eC", "eKV"], [float(v) for v in x]))
        got = parse_named(res, ran, ["eP", "eC", "eKV"], label)
        wanted = "\n".join(f"{k} {fmt(v)}" for k, v in want.items())
        cols = [[fr(fmt(r[i])) for r in rows] for i in range(3)]
        ys = [fr(r[3]) for r in rows]
        for name in want:
            if abs(got[name] - want[name]) <= 1e-4 * abs(want[name]):
                continue
            hint = ""
            if got["eKV"] == 0:
                hint = (" Your `eKV` is 0: the fit ignored the K column. All three rates have to be found together, "
                        "because the columns P, C and K all help to explain E.")
            elif len(rows) >= 6:
                wc = ls_solve(cols + [[Fraction(1)] * len(rows)], ys)
                if wc and rel_diff(wc[:3], [got[k] for k in want]) < 1e-3:
                    hint = (" Your numbers match a fit with an extra constant term (a fourth unknown that is added to "
                            "every prediction). The law has no constant term: zero tokens cost zero joules.")
            if not hint and len(rows) >= 3:
                sep = [float(sum(a * y for a, y in zip(c, ys)) / sum(a * a for a in c)) for c in cols]
                if rel_diff(sep, [got[k] for k in want]) < 1e-3:
                    hint = (" Your numbers match three separate one-column fits. The three rates must be found at the "
                            "same time: choose them together so the total squared error is smallest.")
            raise Fail(f"`{ran}` printed `{name} {fmt(got[name])}` for {label}, but the least-squares answer is "
                       f"`{name} {fmt(want[name])}` (accepted within 1e-4 relative; do not round the numbers).{hint}",
                       wanted, cut_lines(res.lines()))
