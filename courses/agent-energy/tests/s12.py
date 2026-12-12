"""Stage 12: quality. `quality RESULTS` prints the rate and its Wilson range.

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


def wilson(passed, total):
    z = 1.96
    n = total
    p = passed / total
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def run(ctx):
    rng = ctx.rng
    names = ["solo", "team", "debate", "mgr", "voters", "fast", "slow", "big", "small", "plan"]
    rng.shuffle(names)
    cases = [
        ("the tiny example (all numbers invented): `a` got 16 of 20 right, so its rate is 0.8, the Wilson range is "
         "about 0.584 to 0.919, and 50 / 0.8 = 62.5 joules per correct answer", [("a", 16, 20, "50")]),
        ("a design that got nothing right (so `joules_per_correct` is the word none)", [("zero", 0, 10, "3.5")]),
        ("a design that got everything right, and one task only", [("all", 25, 25, "12"), ("one", 1, 1, "7"), ("none1", 0, 1, "7")]),
    ]
    rows = []
    for i in range(6):
        total = rng.choice([5, 10, 20, 37, 50, 100, 400, 1000])
        passed = rng.randrange(0, total + 1)
        rows.append((names[i], passed, total, fmt(round(rng.uniform(0.5, 400), rng.choice([0, 2, 4])) or 1)))
    cases.append(("six invented designs in a random order", rows))
    cases.append(("two designs with a blank last line", [("p", 7, 30, "10.25"), ("q", 90, 100, "0.125")], "blank"))
    for case in cases:
        label, rows = case[0], case[1]
        text = "\n".join(f"{n} {p} {t} {j}" for n, p, t, j in rows) + ("\n\n" if len(case) > 2 else "\n")
        path = put(ctx, "results", text)
        label = f"RESULTS {inline(text)} ({label})"
        ran, res = go(ctx, ["quality", path], label)
        lines = res.lines()
        if len(lines) != len(rows):
            raise Fail(f"`{ran}` printed {len(lines)} lines for {label} but there are {len(rows)} designs, "
                       f"so {len(rows)} lines were expected, one per design, in input order.",
                       "name rate low high joules_per_correct", cut_lines(lines))
        wanted = []
        for n, p, t, j in rows:
            lo, hi = wilson(p, t)
            wanted.append(f"{n} {fmt(p / t)} {fmt(lo)} {fmt(hi)} {fmt(float(j) / (p / t)) if p else 'none'}")
        for i, ((n, p, t, j), line) in enumerate(zip(rows, lines)):
            m = re.fullmatch(r"(\S+) (" + NUM + ") (" + NUM + ") (" + NUM + ") (" + NUM + r"|none)", line)
            if not m:
                raise Fail(f"Line {i + 1} printed by `{ran}` for {label} is not in the form `name rate low high "
                           f"joules_per_correct` (it is {line[:70]!r}). Print the word none when nothing was passed.",
                           cut_lines(wanted), cut_lines(lines))
            if m.group(1) != n:
                raise Fail(f"Line {i + 1} printed by `{ran}` should be about `{n}` (keep the input order) but starts "
                           f"with `{m.group(1)}`.", cut_lines(wanted), cut_lines(lines))
            rate, lo, hi = (float(m.group(k)) for k in (2, 3, 4))
            per = m.group(5)
            if not all(math.isfinite(v) for v in (rate, lo, hi)):
                raise Fail(f"Line {i + 1} printed by `{ran}` has a number that is not usable: {line[:70]!r}.",
                           cut_lines(wanted), cut_lines(lines))
            wlo, whi = wilson(p, t)
            r = p / t
            plain_lo, plain_hi = max(0.0, r - 1.96 * math.sqrt(r * (1 - r) / t)), min(1.0, r + 1.96 * math.sqrt(r * (1 - r) / t))
            for field, g, w, alts in [
                ("rate", rate, r, []),
                ("low", lo, wlo, [(plain_lo, "That is the plain 'rate minus 1.96 standard errors'. It is too narrow for few tasks and "
                                   "can be wrong near 0 and 1. Use the Wilson formula from the lesson.")]),
                ("high", hi, whi, [(plain_hi, "That is the plain 'rate plus 1.96 standard errors'. Use the Wilson formula from the lesson.")]),
            ]:
                if not close(g, w):
                    raise Fail(f"`{ran}` printed `{field}` = {fmt(g)} for design `{n}` ({p} of {t}) in {label}, but it "
                               f"should be {fmt(w)} (Wilson range, z = 1.96).{hint_for(g, alts)}",
                               cut_lines(wanted), cut_lines(lines))
            if p == 0:
                if per != "none":
                    raise Fail(f"`{ran}` printed {per} as `joules_per_correct` for design `{n}` in {label}, but with 0 "
                               f"correct answers there is no energy per correct answer: print the word none (not 0 and "
                               f"not an error).", cut_lines(wanted), cut_lines(lines))
            else:
                want = float(j) / r
                if per == "none":
                    raise Fail(f"`{ran}` printed none as `joules_per_correct` for design `{n}` in {label}, but "
                               f"{p} of {t} were right, so it should be {fmt(want)}.", cut_lines(wanted), cut_lines(lines))
                g = float(per)
                if not close(g, want):
                    alts = [(float(j) * r, "That is joules times rate. Energy per correct answer is joules divided by the rate: "
                                           "a design that is right half the time needs twice the energy per correct answer."),
                            (float(j), "That is the energy per task. Divide by the rate to get the energy per correct answer.")]
                    raise Fail(f"`{ran}` printed {fmt(g)} as `joules_per_correct` for design `{n}` ({p} of {t}, "
                               f"{j} joules per task) in {label}, but it should be {fmt(want)}.{hint_for(g, alts)}",
                               cut_lines(wanted), cut_lines(lines))
