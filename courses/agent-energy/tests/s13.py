"""Stage 13: choose. `choose TARGET RESULTS` keeps the designs nobody beats and picks one. `trial COUNTS`, the decision,
says how long to go on testing.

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


def wilson_low(passed, total):
    z = 1.96
    n = total
    p = passed / total
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half)


# ---------------- the decision: how long to test

MOST = 200            # tasks in the test set
PAIR = 6621 + 25731   # joules: one task done by the old design and by the new one, from stage 11
USELESS_LIMIT = 6     # percent of useless designs that are shipped
MISSED_LIMIT = 25     # percent of better designs that are not shipped
ENERGY_LIMIT = 2.4    # megajoules for each idea
NIGHTS_LIMIT = 6
# Invented: how often only the new design, and only the old one, gets a task right.
IDEAS = {"no gain": (0.15, 0.15), "gain of 20 points": (0.30, 0.10), "gain of 40 points": (0.45, 0.05)}


def verdicts(ctx, tasks, marks):
    """Ask `trial` about many ideas that have run the same number of tasks. Returns "ship", "stay" or a number."""
    text = "".join(f"{tasks} {new} {old}\n" for new, old in marks)
    label = f"COUNTS {inline(text, 3)}"
    ran, res = go(ctx, ["trial", put(ctx, "counts", text)], label)
    lines = res.lines()
    if len(lines) != len(marks):
        raise Fail(f"`{ran}` printed {len(lines)} lines for {label}, but {len(marks)} were expected, one for each line of "
                   f"the file.", f"{len(marks)} lines", cut_lines(lines))
    answers = []
    for (new, old), line in zip(marks, lines):
        shown = f"`{ran}` printed `{line[:40]}` for the line `{tasks} {new} {old}`"
        m = re.fullmatch(r"ship|stay|test ([1-9]\d*)", line)
        if not m:
            raise Fail(f"{shown}. A line is `ship`, `stay` or `test N`, with N a whole number from 1 on.",
                       "ship, stay or test N", line)
        if m[1] and tasks + int(m[1]) > MOST:
            raise Fail(f"{shown}, but only {MOST - tasks} of the {MOST} tasks are left.",
                       "ship or stay" if tasks == MOST else f"at most test {MOST - tasks}", line)
        if not tasks and not m[1]:
            raise Fail(f"{shown}. Nothing has been tested yet, so there is nothing to decide on.", "test N", line)
        answers.append(int(m[1]) if m[1] else line)
    return answers


def play(ctx):
    """What the rule does with each kind of idea. All ways a test can go are followed with their exact chances, so
    there is no luck in the result. Ways with a chance below one in a thousand million are left out."""
    known = {}
    done = {name: {"ship": 0.0, "stay": 0.0, "tasks": 0.0, "nights": 0.0} for name in IDEAS}
    # on the way: idea -> the number of tasks at which it is looked at again -> {(new, old): chance}
    way = {name: {0: {(0, 0): 1.0}} for name in IDEAS}
    for tasks in range(MOST + 1):
        here = {name: way[name].pop(tasks, {}) for name in IDEAS}
        marks = sorted(set().union(*here.values()))
        if marks:
            known = dict(zip(marks, verdicts(ctx, tasks, marks)))
        for name, states in here.items():
            result = done[name]
            for mark, chance in states.items():
                answer = known[mark]
                if isinstance(answer, str):
                    result[answer] += chance
                    result["tasks"] += chance * tasks
                else:
                    result["nights"] += chance
                    group = way[name].setdefault(tasks + answer, {})
                    group[mark] = group.get(mark, 0) + chance
            new, old = IDEAS[name]
            for again, states in way[name].items():  # one more task for everything that is still open
                after = {}
                for (a, b), chance in states.items():
                    for mark, part in (((a + 1, b), new), ((a, b + 1), old), ((a, b), 1 - new - old)):
                        after[mark] = after.get(mark, 0) + chance * part
                way[name][again] = {mark: chance for mark, chance in after.items() if chance > 1e-9}
    return done


def tells(true, other):
    """How much one result tells between two sets of chances, when `true` holds: the Kullback-Leibler divergence."""
    return sum(p * math.log(p / q) for p, q in zip(true, other))


def least_tasks(name):
    """The fewest tasks, on average, for any rule within the limits, whenever it stops: the tasks times what one task
    tells are at least what the decision needs (arXiv 2504.19952, Lemma 3.4)."""
    chances = {idea: (new, old, 1 - new - old) for idea, (new, old) in IDEAS.items()}
    useless, missed = USELESS_LIMIT / 100, MISSED_LIMIT / 100
    if name == "no gain":  # it says stay to 94 of 100 of these, and to at most 25 of 100 better ones
        return tells((1 - useless, useless), (missed, 1 - missed)) / tells(chances[name], chances["gain of 20 points"])
    return tells((1 - missed, missed), (useless, 1 - useless)) / tells(chances[name], chances["no gain"])


def trial(ctx):
    """Decision: when to stop testing. Wrong decisions against energy and nights."""
    for mark, want, why in (((90, 10), "ship", "The new design won 90 of the 100 tasks where the two differed."),
                            ((10, 90), "stay", "The new design lost 90 of the 100 tasks where the two differed."),
                            ((0, 0), "stay", "The two designs never differed, and the new one costs more.")):
        got = verdicts(ctx, MOST, [mark])[0]
        if got != want:
            raise Fail(f"After all {MOST} tasks, with the line `{MOST} {mark[0]} {mark[1]}`, your program printed `{got}`. "
                       f"{why}", want, got)
    done = play(ctx)
    useless, missed = 100 * done["no gain"]["ship"], 100 * done["gain of 20 points"]["stay"]
    ctx.measure("useless designs shipped", useless, "in 100", 0, USELESS_LIMIT,
                think="How often does your rule look at the marks, and what is the chance of a lucky moment in all of them?")
    ctx.measure("better designs missed (gain of 20 points)", missed, "in 100", 0, MISSED_LIMIT,
                think="How clear is a gain of 20 points after the number of tasks you run?")
    right = useless <= USELESS_LIMIT and missed <= MISSED_LIMIT  # the floor holds only for a rule that is right this often
    for name, result in done.items():
        enough = right and (name == "no gain" or 100 * result["stay"] <= MISSED_LIMIT)
        ctx.measure(f"energy, {name}", result["tasks"] * PAIR / 1e6, "MJ an idea",
                    least_tasks(name) * PAIR / 1e6 if enough else None, ENERGY_LIMIT,
                    think="Which ideas could you have decided earlier?")
    ctx.measure("nights, for the slowest kind of idea", max(r["nights"] for r in done.values()), "nights", 1, NIGHTS_LIMIT,
                think="Each `test N` is one more night. What do you learn in it?")


def run(ctx):
    rng = ctx.rng
    cases = [
        ("the tiny example (invented results): `c` is beaten by `a` and by `b` (both are cheaper and better). "
         "`a` and `b` stay: `a` is cheaper, `b` is better. Rate 0.85 is needed: only `b` reaches it, but 9 of 10 is "
         "too few tasks to be sure (its low end is below 0.85)",
         "0.85", [("a", 8, 10, "5"), ("b", 9, 10, "8"), ("c", 7, 10, "9")]),
        ("two identical designs (neither beats the other, so both stay) and a worse one",
         "0.5", [("x", 8, 10, "5"), ("worse", 5, 10, "6"), ("y", 8, 10, "5")]),
        ("the target is exactly the rate of the cheapest good design (rate >= target counts)",
         "0.8", [("cheap", 16, 20, "4"), ("good", 19, 20, "6"), ("low", 12, 20, "2")]),
        ("equal joules but different rates (the better one beats the other)",
         "0.6", [("m", 6, 10, "5"), ("n", 9, 10, "5"), ("o", 5, 10, "3")]),
        ("equal rate but different joules (the cheaper one beats the other)",
         "0.5", [("k", 7, 10, "4"), ("l", 7, 10, "9"), ("j", 9, 10, "12")]),
        ("nothing reaches the target", "0.99", [("a", 8, 10, "5"), ("b", 9, 10, "8")]),
        ("target 1 and a design that got everything right", "1", [("a", 9, 10, "5"), ("perfect", 10, 10, "8")]),
        ("target 0 (the cheapest design is picked)", "0", [("a", 0, 10, "2"), ("b", 9, 10, "8"), ("c", 3, 10, "5")]),
        ("a single design", "0.5", [("only", 30, 40, "7")]),
        ("a large test where the pick is certain", "0.9", [("big", 980, 1000, "30"), ("cheap", 600, 1000, "5"), ("lux", 995, 1000, "90")]),
        ("equal joules, equal rate: which one is picked is free", "0.7", [("u", 8, 10, "5"), ("v", 80, 100, "5")]),
    ]
    for _ in range(40):
        n = rng.randrange(6, 12)
        rows = []
        for i in range(n):
            total = rng.choice([10, 20, 50, 100, 200, 1000])
            rows.append((f"d{i + 1}", rng.randrange(max(1, total // 2), total + 1), total, fmt(rng.choice([3, 5, 8, 12, 20, 35, 60, 90]) if rng.random() < 0.3 else round(rng.uniform(2, 100), 1))))
        pool = sorted({rate for rate in (Decimal(p) / Decimal(t) for _, p, t, _ in rows)})
        target = fmt(float(rng.choice(pool))) if rng.random() < 0.5 else fmt(round(rng.uniform(0.5, 0.99), 2))
        cases.append((f"{n} random designs (invented results)", target, rows))
        if len(cases) >= 16:
            break
    for label, target, rows in cases:
        text = "\n".join(f"{n} {p} {t} {j}" for n, p, t, j in rows) + "\n"
        path = put(ctx, "results", text)
        tg = fr(target)
        info = {n: {"rate": Fraction(p, t), "j": fr(j), "low": wilson_low(p, t), "p": p, "t": t} for n, p, t, j in rows}
        # a comparison against the target that rounding could flip would be unfair: skip such random cases
        if any(abs(v["low"] - float(tg)) < 1e-6 for v in info.values()) and len(rows) > 5:
            continue
        beaten = lambda a, b: (a["j"] <= b["j"] and a["rate"] >= b["rate"] and (a["j"] < b["j"] or a["rate"] > b["rate"]))
        keep = {n for n, v in info.items() if not any(beaten(o, v) for m, o in info.items() if m != n)}
        ok = [n for n, v in info.items() if v["rate"] >= tg]
        picks = set()
        if ok:
            bj = min(info[n]["j"] for n in ok)
            cheap = [n for n in ok if info[n]["j"] == bj]
            br = max(info[n]["rate"] for n in cheap)
            picks = {n for n in cheap if info[n]["rate"] == br}
        order_j = sorted(info[n]["j"] for n in keep)
        table = "; ".join(f"{n}: rate {fmt(float(v['rate']))}, joules {fmt(float(v['j']))}, low {fmt(v['low'])}" for n, v in info.items())
        shown = f"TARGET {target} and RESULTS {inline(text, 6)} ({label})"
        wanted = [f"keep {n}" for n in sorted(keep, key=lambda n: info[n]["j"])] + [f"pick {sorted(picks)[0] if picks else 'none'}",
                                                                                     "sure " + ("yes" if picks and info[sorted(picks)[0]]["low"] >= float(tg) else "no")]
        extra = f" The numbers: {table}." if len(rows) <= 7 else ""
        ran, res = go(ctx, ["choose", target, path], shown)
        lines = res.lines()
        if len(lines) < 3 or not re.fullmatch(r"pick \S+", lines[-2]) or not re.fullmatch(r"sure (yes|no)", lines[-1]) \
                or not all(re.fullmatch(r"keep \S+", l) for l in lines[:-2]):
            raise Fail(f"`{ran}` must print one `keep NAME` line for each design that stays, then `pick NAME` (or "
                       f"`pick none`), then `sure yes` or `sure no`. Output for {shown} did not look like that.",
                       cut_lines(wanted), cut_lines(lines))
        got_keep = [l.split()[1] for l in lines[:-2]]
        if sorted(got_keep) != sorted(keep):
            lost, add = sorted(keep - set(got_keep)), sorted(set(got_keep) - keep)
            why = ""
            if add:
                why = " A design is beaten when another is no more expensive AND no worse in rate, and better in at least one."
            if lost:
                why += " Two identical designs do not beat each other: keep both." if len(keep) > 1 else ""
            raise Fail(f"`{ran}` printed the wrong `keep` lines for {shown}. Missing: {', '.join(lost) or 'nothing'}. "
                       f"Should not be there: {', '.join(add) or 'nothing'} (it is beaten by another design).{why}{extra}",
                       cut_lines(wanted), cut_lines(lines))
        for i, nm in enumerate(got_keep):
            if not close(float(info[nm]["j"]), float(order_j[i]), 1e-12, 0):
                raise Fail(f"`{ran}` printed the `keep` lines in the wrong order for {shown}: lowest joules first. "
                           f"`{nm}` ({fmt(float(info[nm]['j']))} J) is on line {i + 1}, which should hold a design with "
                           f"{fmt(float(order_j[i]))} J.{extra}", cut_lines(wanted), cut_lines(lines))
        pick = lines[-2].split()[1]
        if picks:
            if pick not in picks:
                best_rate = max(rows, key=lambda r: Fraction(r[1], r[2]))[0]
                hint = " That is the design with the best rate; the pick is the CHEAPEST one that reaches the target." if pick == best_rate else ""
                if pick == "none":
                    hint = f" A design with rate >= {target} exists: a rate equal to the target counts."
                raise Fail(f"`{ran}` printed `pick {pick}` for {shown}, but it should be `pick {sorted(picks)[0]}`: the lowest "
                           f"joules among the designs with rate >= {target}.{hint}{extra}", cut_lines(wanted), cut_lines(lines))
            sure = "yes" if info[pick]["low"] >= float(tg) else "no"
        else:
            if pick != "none":
                raise Fail(f"`{ran}` printed `pick {pick}` for {shown}, but no design has rate >= {target}, so it should "
                           f"be `pick none`.{extra}", cut_lines(wanted), cut_lines(lines))
            sure = "no"
        if lines[-1] != "sure " + sure:
            raise Fail(f"`{ran}` printed `{lines[-1]}` for {shown}, but it should be `sure {sure}`: `sure yes` needs the "
                       f"LOW end of the picked design's range (not its rate) to be at least {target}"
                       f"{'' if picks else '; with `pick none` it is always sure no'}.{extra}", cut_lines(wanted), cut_lines(lines))
    trial(ctx)
