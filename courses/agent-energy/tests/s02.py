"""Stage 2: context. `context P C` prints `exact N` and `formula N`.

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


def run(ctx):
    rng = ctx.rng
    cases = [
        (3, 2, "the tiny example: after a prompt of 3 tokens the model writes 2 tokens. The first looks back at 3 "
               "tokens, the second at 4, so `exact` is 7. The formula gives 3*2 + 2*2/2 = 8"),
        (0, 0, "no tokens at all"),
        (5, 0, "a prompt but nothing written"),
        (0, 1, "an empty prompt and one written token"),
        (1000, 1, "one written token after a long prompt"),
        (10, 10, "10 tokens after 10 (exact 145, formula 150)"),
        (rng.randrange(100, 5000), rng.randrange(2, 300) * 2 + 1, "a random call with an odd number of written tokens"),
        (rng.randrange(100, 5000), rng.randrange(200, 3000) * 2, "a random call with an even number of written tokens"),
        (rng.randrange(50000, 150000), rng.randrange(2000, 20000), "a long prompt and a long answer"),
    ]
    for P, C, label in cases:
        label = f"P={P}, C={C} ({label})"
        ran, res = go(ctx, ["context", P, C], label)
        want = {"exact": P * C + C * (C - 1) // 2, "formula": P * C + C * C / 2}
        alts = {
            "exact": [
                (P * C + C * (C + 1) // 2, "That counts P + j for token j. The first written token looks back at P tokens "
                 "(the prompt only), so token j looks back at P + j - 1."),
                (sum(P + j - 1 for j in range(1, C)), "The last token is missing: j goes from 1 to C included."),
                (P * C + C * C / 2, "That is the formula, not the exact count. `exact` adds up the looking back one token at a time."),
            ],
            "formula": [
                (P * C + C * C, "The formula is P*C + C*C/2: do not forget the half."),
                (P * C + C * (C - 1) // 2, "That is the exact sum. `formula` is P*C + C*C/2."),
            ],
        }
        check_named(res, ran, want, label, alts, tight=("exact", "formula"))
