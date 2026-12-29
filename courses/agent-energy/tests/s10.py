"""Stage 10: batch. `batch RATES TABLE B SPLIT_CALLS`, and `serve SERVICE TABLE ARRIVALS`, the decision.

Self-contained: it needs only crux_test and the standard library. Expected answers are
worked out here with exact arithmetic, never read from a file. Built from shared pieces; edit with care.
"""
import json
import math
import random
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


# ---------------- the decision: when a server starts a batch

SERVICE = {"watts": 240, "answer_tokens": 100}
CARD = [(1, 5.03), (2, 2.63), (4, 1.34), (8, 0.68), (16, 0.36), (32, 0.20), (64, 0.121)]
JOULES_LIMIT = 120  # for each answer: 30 answers for a watt-hour
WAIT_LIMIT = 10     # seconds, for 95 answers in 100
LOADS = (("quiet", 1, 2000), ("busy", 10, 5000))  # name, requests a second, requests


def batch_size(count, table):
    return min(b for b in table if b >= count)


def batch_seconds(count, table):
    size = batch_size(count, table)
    return SERVICE["answer_tokens"] * size * table[size] / SERVICE["watts"]


def batches_of(ctx, arrivals, label, whole=True):
    """Run `serve` and return its batches as (start, count, first request). Breaking a rule is a Fail."""
    table = dict(CARD)
    text = "\n".join(repr(t) for t in arrivals) + "\n"
    ran, res = go(ctx, ["serve", put_json(ctx, "service", SERVICE), put(ctx, "table", table_text(CARD)),
                        put(ctx, "arrivals", text)], label)
    lines, rows = parse_rows(res, ran, "nn", "start count", label)
    batches, first, free = [], 0, 0.0
    for number, (start, count) in enumerate(rows, 1):
        def bad(why):
            raise Fail(f"`{ran}` printed `{lines[number - 1]}` on line {number} for {label}. {why}",
                       "batches that the card can run", cut_lines(lines[max(0, number - 3):number + 1]))
        if count != int(count) or not 1 <= count <= max(table):
            bad(f"A batch holds a whole number of requests, from 1 to {max(table)}, the largest size in the table.")
        count = int(count)
        if first + count > len(arrivals):
            bad(f"There are only {len(arrivals)} requests, and this batch would need more.")
        if start < arrivals[first + count - 1] - 1e-9:
            bad(f"It starts at {start:.3f}, but its last request arrives at {arrivals[first + count - 1]:.3f}.")
        if start < free - 1e-6:
            bad(f"The card is still busy with the batch before it until {free:.3f}.")
        batches.append((start, count, first))
        first += count
        free = start + batch_seconds(count, table)
    if whole and first < len(arrivals):
        raise Fail(f"`{ran}` answered {first} of {len(arrivals)} requests for {label}. Everybody must get an answer, "
                   f"also the last one.", f"{len(arrivals)} requests in batches", f"{first} requests in batches")
    return batches


def looks_ahead(ctx, arrivals, batches, label):
    """A batch may depend only on requests that have arrived. Cut the file off, and the batches before must stay."""
    for cut in ctx.rng.sample(range(20, len(arrivals) - 1), 5):
        now = arrivals[cut]
        want = [(round(s, 6), c) for s, c, _ in batches if s < now - 1e-6]
        got = [(round(s, 6), c) for s, c, _ in batches_of(ctx, arrivals[:cut + 1], f"{label}, cut off at {now:.3f} seconds")
               if s < now - 1e-6]
        if got != want:
            i = next((i for i, (a, b) in enumerate(zip(got, want)) if a != b), min(len(got), len(want)))
            raise Fail(f"Your server knows the future. With all requests of {label} it starts other batches before second "
                       f"{now:.3f} than with a file that ends there. At every moment, use only the requests that have "
                       f"arrived by then, and do not take the end of the file as news.",
                       f"batch {i + 1}: {want[i] if i < len(want) else 'none yet'}",
                       f"batch {i + 1}: {got[i] if i < len(got) else 'none yet'}")


def serve(ctx):
    """Decision: when to start a batch. The energy of an answer against the time until it is there."""
    table = dict(CARD)
    batches_of(ctx, [0.0], "one request at second 0")
    batches_of(ctx, [1.0] * 70, "70 requests at the same moment")
    for name, pace, count in LOADS:
        rng, now, arrivals = random.Random(pace), 0.0, []  # a fixed start: the same requests in every run
        for _ in range(count):
            now += rng.expovariate(pace)
            arrivals.append(round(now, 4))
        label = f"the {name} hour ({count} requests, about {pace} a second)"
        batches = batches_of(ctx, arrivals, label)
        looks_ahead(ctx, arrivals, batches, label)
        joules = sum(batch_seconds(c, table) * SERVICE["watts"] for _, c, _ in batches) / count
        waits = sorted(s + batch_seconds(c, table) - arrivals[i] for s, c, first in batches for i in range(first, first + c))
        ctx.measure(f"writing energy, {name}", joules, "J an answer", min(table.values()) * SERVICE["answer_tokens"],
                    JOULES_LIMIT, think="How many places of a batch are filled when it starts?")
        ctx.measure(f"95 in 100 answered within, {name}", waits[math.ceil(0.95 * count) - 1], "seconds",
                    batch_seconds(1, table), WAIT_LIMIT, think="What is the oldest request waiting for?")


def run(ctx):
    rng = ctx.rng
    rt = {"eP_new": 4, "eP_hit": 1, "eC": 2, "eKV": 0.5}
    table_t = [(1, 10), (4, 5)]
    cases = [
        (rt, table_t, 4, [(10, 0, 4), (6, 10, 2)],
         "the tiny example: prefill = 4*10 + 4*6 + 1*10 = 74, decode = 2*6 = 12 times eC(4)/eC(1) = 5/10 = 0.5 gives 6, "
         "context = 0.5*(K=48) + 0.5*(K=34) = 41; total = 121, so the shares are 61.157..%, 4.958..% and 33.884..%"),
        (rt, table_t, 1, [(10, 0, 4), (6, 10, 2)], "batch size 1 (nothing changes)"),
        (rt, table_t, 4, [], "an empty calls file (all 7 numbers are 0)"),
        (rt, table_t, 4, [(0, 0, 0), (0, 0, 0)], "calls with zero tokens only (total 0, so all shares are 0)"),
    ]
    for _ in range(3):
        rows = rand_table(rng)
        s = rand_shape(rng)
        d = rng.choice([{"topology": "manager", "agents": 2, "rounds": 2, "message": 120},
                        {"topology": "debate", "agents": 3, "rounds": 2, "message": 90},
                        {"topology": "parallel", "agents": 3}, {"topology": "single"}])
        calls = design_split(d, dict(s, steps=min(s["steps"], 3)))
        sizes = [b for b, _ in rows]
        cases.append((rand_rates(rng), rows, rng.choice(sizes), calls, f"a random {d['topology']} design with a shuffled table"))
    for rates, rows, B, calls, label in cases:
        rpath = put_json(ctx, "rates", rates)
        tpath = put(ctx, "table", table_text(rows))
        cpath = put(ctx, "calls", "\n".join(f"{a} {b} {c}" for a, b, c in calls) + ("\n" if calls else ""))
        label = f"RATES {json.dumps(rates)}, TABLE {inline(table_text(rows))}, B={B} and {len(calls)} split calls ({label})"
        ran, res = go(ctx, ["batch", rpath, tpath, B, cpath], label)
        table = dict(rows)
        factor = table[B] / table[1]
        pre, dec, con = split_parts(rates, calls, factor)
        total = pre + dec + con
        want = {"prefill": pre, "decode": dec, "context": con, "total": total}
        for k, v in (("prefill", pre), ("decode", dec), ("context", con)):
            want[k + "_share"] = 100 * v / total if total else 0
        _, _, con0 = split_parts(rates, calls)
        _, dec0, _ = split_parts(rates, calls)
        inv = table[1] / table[B]
        decinv = split_parts(rates, calls, inv)[1]
        alts = {
            "decode": [(dec0, "The decode part must be multiplied by eC(B)/eC(1) from the table."),
                       (decinv, "The factor is eC(B)/eC(1), the other way round.")],
            "context": [(con0 * factor, "Only decode changes with the batch size. Looking back (context) and reading (prefill) cost the same.")],
            "total": [(pre + dec0 + con0, "The total must use the changed decode.")],
        }
        for k in ("prefill", "decode", "context"):
            alts[k + "_share"] = [(want[k + "_share"] / 100, "Shares are in percent: 100 means everything.")] if total else []
        check_named(res, ran, want, label, alts)
    rates = rand_rates(rng)
    rows = [(1, 5.375), (2, 3.5), (8, 1.9)]
    rpath = put_json(ctx, "rates", rates)
    tpath = put(ctx, "table", table_text(rows))
    cpath = put(ctx, "calls", "100 0 20\n30 100 10\n")
    ran, res = go_nocheck(ctx, ["batch", rpath, tpath, 3, cpath], "a batch size that is not in the table")
    if res.code == 0:
        raise Fail(f"`{ran}` finished normally, but B=3 is not in the table ({inline(table_text(rows))}). "
                   f"Guessing a factor would hide a mistake: the program must stop with an error (nonzero exit code).",
                   "a nonzero exit code", cut_lines(res.lines(), 8))
    serve(ctx)
