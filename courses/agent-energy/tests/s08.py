"""Stage 8: cache. `cache SHAPE`, `cache-energy RATES SPLIT_CALLS` and `history RATES SHAPE`, the decision.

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


def as_ints(rows):
    return [tuple(float(v) for v in r) for r in rows]


# ---------------- the decision: which earlier steps an agent still sends

BUSY = {"eP_new": 0.042, "eP_hit": 0.003, "eC": 0.129, "eKV": 1.7e-5}  # a server that shares its writing steps
JOB = {"prompt": 2000, "steps": 0, "step_tokens": 150, "tool_tokens": 800, "answer_tokens": 400}
JOULES_LIMIT = 360  # for each step: 30 watt-hours for a job of 300 steps
REPEATS_LIMIT = 33  # in 100 steps: 1000 seconds in a job of 300 steps, 10 seconds each


def sent_steps(ctx, shape, label):
    """Run `history` and return, for each call, the list of steps it sends. Breaking a rule is a Fail."""
    ran, res = go(ctx, ["history", put_json(ctx, "rates", BUSY), put_json(ctx, "shape", shape)], label)
    lines = res.lines()
    calls = shape["steps"] + 1
    if len(lines) != calls:
        raise Fail(f"`{ran}` printed {len(lines)} lines for {label}, but the agent makes {calls} calls.",
                   f"{calls} lines, one for each call", cut_lines(lines))
    plan = []
    for j, line in enumerate(lines):
        def bad(why):
            raise Fail(f"`{ran}` printed `{line[:60]}` for call {j} (counting from 0) of {label}. {why}",
                       "the numbers of the steps this call sends, smallest first, or the word none", line[:200])
        if line != "none" and not re.fullmatch(r"\d+( \d+)*", line):
            bad("A line is a list of whole numbers with one space between them, or the word none.")
        kept = [] if line == "none" else [int(x) for x in line.split()]
        if any(b <= a for a, b in zip(kept, kept[1:])):
            bad("The step numbers must go up.")
        if kept and kept[-1] >= j:
            bad(f"Step {kept[-1]} has not happened yet.")
        if j and (not kept or kept[-1] != j - 1):
            bad(f"The newest step, {j - 1}, must always be there: the agent has to see the result it just asked for.")
        back = set(kept) - {j - 1} - set(plan[-1] if plan else [])
        if back:
            bad(f"Step {min(back)} was left out before. What is cleared is gone: the agent can only ask again.")
        plan.append(kept)
    return plan


def history_joules(rates, shape, plan):
    """Reading and looking back. A call hits the prompt and the steps that start its text and that of the last call."""
    size, total, before = shape["step_tokens"] + shape["tool_tokens"], 0, None
    for j, kept in enumerate(plan):
        same = 0
        while before is not None and same < min(len(before), len(kept)) and before[same] == kept[same]:
            same += 1
        prompt = shape["prompt"] + size * len(kept)
        hit = 0 if before is None else shape["prompt"] + size * same
        written = shape["step_tokens"] if j < shape["steps"] else shape["answer_tokens"]
        total += rates["eP_new"] * (prompt - hit) + rates["eP_hit"] * hit + rates["eKV"] * K_of(prompt, written)
        before = kept
    return total


def repeats(plan):
    """How often the agent needs a step that was cleared, on average. Our own invented model: every call from the
    second on uses one earlier step, and the step from `age` steps ago is used with a chance in proportion to 1/age.
    This is the exact average, so there is no luck in it."""
    total = 0
    for j, kept in enumerate(plan):
        have = set(kept)
        weights = [1 / age for age in range(1, j + 1)]
        total += sum(w for age, w in enumerate(weights, 1) if j - age not in have) / sum(weights) if j else 0
    return total


def history(ctx):
    """Decision: what to do with a growing history. The energy it costs, against the steps that are missed later."""
    for steps in (0, 1, 7):
        shape = rand_shape(ctx.rng, steps)
        sent_steps(ctx, shape, f"SHAPE {json.dumps(shape)}")
    short, long = (sent_steps(ctx, JOB | {"steps": n}, f"a job of {n} steps") for n in (30, 300))
    first = next((j for j in range(30) if short[j] != long[j]), None)
    if first is not None:
        raise Fail(f"Call {first} sends other steps in a job of 30 steps than in a job of 300. An agent does not know how "
                   f"long its job will be, so a line may depend on the calls before it, but not on `steps`.",
                   " ".join(map(str, long[first])) or "none", " ".join(map(str, short[first])) or "none")
    for n, plan in ((30, short), (300, long)):
        shape = JOB | {"steps": n}
        least = history_joules(BUSY, shape, [[]] + [[j - 1] for j in range(1, n + 1)])
        ctx.measure(f"history energy, {n} steps", history_joules(BUSY, shape, plan) / n, "J a step", least / n, JOULES_LIMIT,
                    think="Which tokens does a call read as new, and which did the call before it leave in the cache?")
        ctx.measure(f"repeated searches, {n} steps", repeats(plan) / n * 100, "in 100 steps", 0, REPEATS_LIMIT,
                    think="How far back does your agent still see just after it has cleared something?")


def run(ctx):
    rng = ctx.rng
    tiny = {"prompt": 100, "steps": 2, "step_tokens": 10, "tool_tokens": 5, "answer_tokens": 20}

    def shape(steps, **kw):
        s = rand_shape(rng, steps)
        s.update(kw)
        return s

    cases = [
        ("the tiny example: the calls are (100 read, 10 written), (115, 10), (130, 20). The first is all new; "
         "the second can reuse the 100 it read before and only 15 are new; the third reuses 115 and 15 are new", tiny),
        ("0 steps", shape(0)),
        ("1 step", shape(1)),
        ("a tool that returns nothing", shape(3, tool_tokens=0)),
        ("a random agent", shape(None)),
        ("a long agent with 20 steps", shape(20)),
    ]
    for label, s in cases:
        path = put_json(ctx, "shape", s)
        label = f"SHAPE {json.dumps(s)} ({label})"
        ran, res = go(ctx, ["cache", path], label)
        pc = shape_pc(s)
        want = grow_split(pc)
        lines, rows = parse_rows(res, ran, "nnn", "new hit C", label)
        got = as_ints(rows)
        if got == as_ints(want):
            continue
        alts = [
            ([(P, prev[0], C) for (P, C), prev in zip(pc[1:], pc)], "`new` must be only the tokens that were not read in the previous call (the whole prompt minus the part you can reuse). "
             "The cached part is counted twice here."),
            ([(P - prev[0] - prev[1], prev[0] + prev[1], C) for (P, C), prev in zip(pc[1:], pc)],
             "The reusable part is the previous call's prompt, not its prompt plus what it wrote."),
        ]
        hint = ""
        if len(got) != len(want):
            hint = f" There should be {len(want)} calls, the same as in the `loop` command."
        else:
            for a, t in alts:
                if got[1:] == as_ints(a) and got[0] == as_ints(want)[0]:
                    hint = " " + t
        wanted = [f"{a} {b} {c}" for a, b, c in want]
        first = next((i for i in range(min(len(got), len(want))) if got[i] != as_ints(want)[i]), None)
        where = f" Line {first + 1} should be `{wanted[first]}` but is `{lines[first]}`." if first is not None else ""
        raise Fail(f"`{ran}` printed the wrong calls for {label}.{where}{hint}", cut_lines(wanted), cut_lines(lines))

    # cache-energy
    r_t = {"eP_new": 2, "eP_hit": 0.5, "eC": 3, "eKV": 1}
    cases = [
        (r_t, [(10, 0, 4), (6, 10, 2)], "\n",
         "the tiny example: prefill = 2*10 + (2*6 + 0.5*10) = 37, decode = 3*(4+2) = 18, the first call reads 10 and "
         "writes 4 so K = 40 + 8 = 48, the second reads 16 and writes 2 so K = 32 + 2 = 34, context = 82, total = 137"),
        (r_t, [], "", "an empty file (everything is 0)"),
        (rand_rates(rng), [(rng.randrange(100, 3000), 0, rng.randrange(10, 400))], "\n", "one call, nothing cached"),
        (rand_rates(rng), [(0, 0, 0), (0, 300, 50), (40, 200, 0)], "\n", "calls with zero tokens"),
    ]
    for _ in range(2):
        calls = [(rng.randrange(100, 3000), 0, rng.randrange(10, 400))]
        for _ in range(rng.randrange(3, 9)):
            calls.append((rng.randrange(0, 1500), rng.randrange(100, 6000), rng.randrange(10, 400)))
        cases.append((rand_rates(rng), calls, "\n\n", "random calls with a blank last line"))
    for rates, calls, end, label in cases:
        text = "\n".join(f"{a} {b} {c}" for a, b, c in calls) + (end if calls else "")
        rpath = put_json(ctx, "rates", rates)
        path = put(ctx, "calls", text)
        label = f"RATES {json.dumps(rates)} and SPLIT CALLS {inline(text)} ({label})"
        ran, res = go(ctx, ["cache-energy", rpath, path], label)
        pre, dec, con = split_parts(rates, calls)
        want = {"prefill": pre, "decode": dec, "context": con, "total": pre + dec + con}
        pre2 = sum(rates["eP_new"] * (a + b) + rates["eP_hit"] * b for a, b, c in calls)
        con2 = sum(rates["eKV"] * K_of(a, c) for a, b, c in calls)
        alts = {
            "prefill": [(pre2, "The cached tokens are priced twice: once as new and once as hit. `new` and `hit` do not overlap."),
                        (sum(rates["eP_new"] * a for a, b, c in calls), "Cached tokens are cheaper, not free: they cost eP_hit each.")],
            "context": [(con2, "K uses the whole prompt, new + hit: the model looks back at cached tokens too."),
                        (sum(rates["eKV"] * K_of(a + 2 * b, c) for a, b, c in calls), "P is new + hit, counted once.")],
            "total": [(pre + dec, "The context energy is missing from the total.")],
        }
        check_named(res, ran, want, label, alts)
    history(ctx)
