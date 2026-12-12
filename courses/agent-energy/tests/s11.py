"""Stage 11: compare. `compare RATES TABLE PLAN` ranks designs.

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
    tiny_shape = {"prompt": 100, "steps": 0, "step_tokens": 10, "tool_tokens": 5, "answer_tokens": 20}
    rt = {"eP_new": 1, "eP_hit": 0.5, "eC": 2, "eKV": 0.001}
    tt = [(1, 4), (2, 2)]
    plans = [
        ("the tiny example: `solo` is one call (100 new, 20 written): prefill 100, decode 40, K = 2000 + 200 = 2200, "
         "context 2.2, so 142.2 joules. `duo` is two such calls plus a call of 140 new: 100 + 100 + 140 prefill, "
         "decode 3*40, context 2.2 + 2.2 + (140*20+200)*0.001 = 7.4: 467.4 joules",
         rt, tt, {"batch": 1, "shape": tiny_shape, "designs": [{"name": "duo", "topology": "parallel", "agents": 2},
                                                              {"name": "solo", "topology": "single"}]}),
    ]
    for label, n_designs, batch in [("one design only", 1, 1), ("four designs", 4, 1), ("six designs and batch 4", 6, 4),
                                    ("seven designs and batch 2 with two equal designs (a tie)", 7, 2)]:
        for _ in range(100):
            s = rand_shape(rng, rng.randrange(0, 5))
            designs = []
            for i in range(n_designs):
                top = rng.choice(["single", "parallel", "manager", "debate"])
                d = {"name": f"{top[:3]}-{i + 1}", "topology": top}
                if top != "single":
                    d["agents"] = rng.randrange(1, 5)
                if top in ("manager", "debate"):
                    d["rounds"] = rng.randrange(1, 4)
                    d["message"] = rng.randrange(50, 250)
                designs.append(d)
            if "tie" in label:
                twin = dict(designs[1], name="twin-of-1")
                designs.append(twin)
            rates = rand_rates(rng)
            tb = rand_table(rng, sorted({1, batch, 2, 8}))
            joules = sorted(sum(split_parts(rates, design_split(d, s), dict(tb)[batch] / dict(tb)[1])) for d in designs)
            # equal values are fine (ties); values that differ only a little would make the order depend on rounding
            if all(b == a or b - a > 1e-5 * a for a, b in zip(joules, joules[1:])) and joules[0] > 0:
                break
        rng.shuffle(designs)
        plans.append((label, rates, tb, {"batch": batch, "shape": s, "designs": designs}))
    for label, rates, tb, plan in plans:
        rpath = put_json(ctx, "rates", rates)
        tpath = put(ctx, "table", table_text(tb))
        ppath = put_json(ctx, "plan", plan)
        label = f"a plan with {len(plan['designs'])} designs ({label}): PLAN {json.dumps(plan)[:700]}"
        ran, res = go(ctx, ["compare", rpath, tpath, ppath], label)
        table = dict(tb)
        exp = {}
        for d in plan["designs"]:
            calls = design_split(d, plan["shape"])
            j = sum(split_parts(rates, calls, table[plan["batch"]] / table[1]))
            exp[d["name"]] = [len(calls), sum(a + b + c for a, b, c in calls), j]
        best = min(v[2] for v in exp.values())
        order = sorted(exp, key=lambda k: exp[k][2])
        wanted = [f"{k} {exp[k][0]} {exp[k][1]} {fmt(exp[k][2])} {fmt(exp[k][2] / 3600)} {fmt(exp[k][2] / best)}" for k in order]
        lines, rows = parse_rows(res, ran, "wnnnnn", "name calls tokens joules wh times", label)
        names = [r[0] for r in rows]
        if sorted(names) != sorted(exp):
            lost = sorted(set(exp) - set(names))
            odd = sorted(set(names) - set(exp)) + sorted(n for n, c in Counter(names).items() if c > 1)
            tie = " Two designs with equal joules are a tie: both must be printed." if lost and len(exp) > len(set(names)) else ""
            raise Fail(f"`{ran}` printed the wrong set of designs for {label}. Expected one line for each of "
                       f"{', '.join(sorted(exp))}." + (f" Missing: {', '.join(lost)}." if lost else "")
                       + (f" Unexpected or repeated: {', '.join(odd)}." if odd else "") + tie, cut_lines(wanted), cut_lines(lines))
        for r in rows:
            name, calls, tokens, joules, wh, times = r
            e = exp[name]
            alts = {
                "calls": [], "tokens": [],
                "joules": [],
                "wh": [(e[2] / 1000, "One watt-hour is 3600 joules (1 watt for 3600 seconds), so wh = joules / 3600.")],
                "times": [(e[2] / max(v[2] for v in exp.values()), "`times` is joules divided by the CHEAPEST design's joules, so the cheapest design has 1."),
                          (e[2] / exp[plan["designs"][0]["name"]][2], "`times` is relative to the cheapest design, not to the first one listed.")],
            }
            tok_nohit = sum(a + c for a, b, c in design_split(next(d for d in plan["designs"] if d["name"] == name), plan["shape"]))
            alts["tokens"] = [(tok_nohit, "`tokens` is new + hit + C for every call: cached (hit) tokens count too.")]
            checks = [("calls", calls, e[0], 1e-12), ("tokens", tokens, e[1], 1e-12), ("joules", joules, e[2], 1e-6),
                      ("wh", wh, e[2] / 3600, 1e-6), ("times", times, e[2] / best, 1e-6)]
            for field, g, w, rel in checks:
                if not close(g, w, rel):
                    raise Fail(f"`{ran}` printed {fmt(g)} as `{field}` of design `{name}` for {label}, but it should be "
                               f"{fmt(w)}.{hint_for(g, alts[field])}", cut_lines(wanted), cut_lines(lines))
        for i, r in enumerate(rows):
            if not close(exp[r[0]][2], exp[order[i]][2], 1e-9, 0):
                raise Fail(f"`{ran}` printed the designs in the wrong order for {label}: the cheapest (fewest joules) "
                           f"must come first. Line {i + 1} is `{r[0]}` ({fmt(exp[r[0]][2])} J) but it should be a design "
                           f"with {fmt(exp[order[i]][2])} J (for example `{order[i]}`).", cut_lines(wanted), cut_lines(lines))
