import bisect
import json
import math
import sys


def lines_of(path):
    with open(path, encoding="utf-8") as f:
        return [line.split() for line in f.read().splitlines() if line.strip()]


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ---- stage 1
def cmd_measure(path):
    for before, after, seconds, idle in lines_of(path):
        joules = (float(after) - float(before)) / 1000 - float(idle) * float(seconds)
        print(max(0.0, joules))


# ---- stage 2
def exact_reads(P, C):
    return sum(P + j - 1 for j in range(1, C + 1))


def reads(P, C):
    return P * C + C * C / 2


def cmd_context(P, C):
    print("exact", exact_reads(P, C))
    print("formula", reads(P, C))


# ---- stage 3
def call_parts(co, P, C):
    K = reads(P, C)
    prefill = co["eP"] * P
    decode = co["eC"] * C
    context = co["eKV"] * K
    return prefill, decode, context, prefill + decode + context


def cmd_call(cpath, P, C):
    prefill, decode, context, total = call_parts(load(cpath), P, C)
    print("prefill", prefill)
    print("decode", decode)
    print("context", context)
    print("total", total)


# ---- stage 4
def cmd_task(cpath, path):
    co = load(cpath)
    calls = [(int(a), int(b)) for a, b in lines_of(path)]
    prompt = sum(p for p, c in calls)
    completion = sum(c for p, c in calls)
    total_reads = sum(reads(p, c) for p, c in calls)
    total = co["eP"] * prompt + co["eC"] * completion + co["eKV"] * total_reads
    print("calls", len(calls))
    print("prompt", prompt)
    print("completion", completion)
    print("reads", total_reads)
    print("total", total)


# ---- stage 5
def solve(A, b):
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for i in range(n):
        piv = max(range(i, n), key=lambda r: abs(M[r][i]))
        M[i], M[piv] = M[piv], M[i]
        for r in range(n):
            if r != i:
                f = M[r][i] / M[i][i]
                M[r] = [x - f * y for x, y in zip(M[r], M[i])]
    return [M[i][n] / M[i][i] for i in range(n)]


def cmd_fit(path):
    rows = [[float(x) for x in r] for r in lines_of(path)]
    cols = [[r[0] for r in rows], [r[1] for r in rows], [r[2] for r in rows]]
    ys = [r[3] for r in rows]
    A = [[sum(a * b for a, b in zip(ci, cj)) for cj in cols] for ci in cols]
    b = [sum(a * y for a, y in zip(ci, ys)) for ci in cols]
    x = solve(A, b)
    print("eP", x[0])
    print("eC", x[1])
    print("eKV", x[2])


# ---- stage 6
def cmd_score(cpath, path):
    co = load(cpath)
    rows = [[float(x) for x in r] for r in lines_of(path)]
    errors = []
    pairs = []
    for P, C, K, E in rows:
        pred = co["eP"] * P + co["eC"] * C + co["eKV"] * K
        errors.append(abs(pred - E) / E * 100)
        pairs.append((pred, E))
    errors.sort()
    n = len(errors)
    if n % 2:
        median = errors[n // 2]
    else:
        median = (errors[n // 2 - 1] + errors[n // 2]) / 2
    mean = sum(E for p, E in pairs) / n
    ss_res = sum((E - p) ** 2 for p, E in pairs)
    ss_tot = sum((E - mean) ** 2 for p, E in pairs)
    print("median_error", median)
    print("r2", 1 - ss_res / ss_tot)


# ---- stage 7
def loop_calls(prompt, steps, step_t, tool_t, answer):
    calls = [(prompt + j * (step_t + tool_t), step_t) for j in range(steps)]
    calls.append((prompt + steps * (step_t + tool_t), answer))
    return calls


def shape_calls(s):
    return loop_calls(s["prompt"], s["steps"], s["step_tokens"], s["tool_tokens"], s["answer_tokens"])


def cmd_loop(path):
    for P, C in shape_calls(load(path)):
        print(P, C)


# ---- stage 8
def grow(conv):
    out = []
    prev = None
    for P, C in conv:
        if prev is None:
            out.append((P, 0, C))
        else:
            out.append((P - prev, prev, C))
        prev = P
    return out


def cmd_cache(path):
    for new, hit, C in grow(shape_calls(load(path))):
        print(new, hit, C)


def history(steps, most=40, after=20):
    kept, plan = [], [[]]
    for step in range(steps):
        kept = kept + [step]
        if len(kept) > most:
            kept = kept[-after:]
        plan.append(kept)
    return plan


def cmd_history(rpath, path):
    for kept in history(load(path)["steps"]):
        print(*kept or ["none"])


def split_parts(rates, calls):
    prefill = decode = context = 0.0
    for new, hit, C in calls:
        prefill += rates["eP_new"] * new + rates["eP_hit"] * hit
        decode += rates["eC"] * C
        context += rates["eKV"] * reads(new + hit, C)
    return prefill, decode, context


def split_calls(path):
    return [(int(a), int(b), int(c)) for a, b, c in lines_of(path)]


def cmd_cache_energy(rpath, path):
    prefill, decode, context = split_parts(load(rpath), split_calls(path))
    print("prefill", prefill)
    print("decode", decode)
    print("context", context)
    print("total", prefill + decode + context)


# ---- stage 9
def design_calls(d, shape):
    top = d["topology"]
    prompt = shape["prompt"]
    steps = shape["steps"]
    st = shape["step_tokens"]
    tl = shape["tool_tokens"]
    answer = shape["answer_tokens"]
    out = []
    if top == "single":
        out += grow(loop_calls(prompt, steps, st, tl, answer))
    elif top == "parallel":
        n = d["agents"]
        for _ in range(n):
            out += grow(loop_calls(prompt, steps, st, tl, answer))
        out.append((prompt + n * answer, 0, answer))
    elif top == "manager":
        n, r, m = d["agents"], d["rounds"], d["message"]
        conv = []
        pm = prompt
        for _ in range(r):
            conv.append((pm, n * m))
            for _ in range(n):
                out += grow(loop_calls(prompt + m, steps, st, tl, answer))
            pm += n * m + n * answer
        conv.append((pm, answer))
        out += grow(conv)
    elif top == "debate":
        n, r, m = d["agents"], d["rounds"], d["message"]
        for _ in range(n):
            conv = loop_calls(prompt, steps, st, tl, m)
            last = conv[-1][0]
            for _ in range(r):
                last += n * m
                conv.append((last, m))
            out += grow(conv)
        out.append((prompt + n * m, 0, answer))
    else:
        sys.exit("unknown topology: " + str(top))
    return out


def cmd_design(path):
    d = load(path)
    for new, hit, C in design_calls(d, d["shape"]):
        print(new, hit, C)


# ---- stage 10
def read_table(path):
    return {int(b): float(e) for b, e in lines_of(path)}


def batch_parts(rates, table, B, calls):
    if B not in table:
        sys.exit("batch size %d is not in the table" % B)
    factor = table[B] / table[1]
    prefill, decode, context = split_parts(rates, calls)
    decode = decode * factor
    return prefill, decode, context


def cmd_batch(rpath, tpath, B, path):
    prefill, decode, context = batch_parts(load(rpath), read_table(tpath), int(B), split_calls(path))
    total = prefill + decode + context
    print("prefill", prefill)
    print("decode", decode)
    print("context", context)
    print("total", total)
    for name, x in (("prefill", prefill), ("decode", decode), ("context", context)):
        print(name + "_share", 100 * x / total if total else 0)


def cmd_serve(spath, tpath, path):
    service, table = load(spath), read_table(tpath)
    arrivals = [float(t) for t, in lines_of(path)]
    first, free = 0, 0.0
    while first < len(arrivals):
        start = max(free, arrivals[first] + 6)
        if first + 8 <= len(arrivals):
            start = min(start, max(free, arrivals[first + 7]))
        count = min(bisect.bisect_right(arrivals, start) - first, max(table))
        size = min(b for b in table if b >= count)
        print(start, count)
        free = start + service["answer_tokens"] * size * table[size] / service["watts"]
        first += count


# ---- stage 11
def cmd_compare(rpath, tpath, ppath):
    rates, table, plan = load(rpath), read_table(tpath), load(ppath)
    rows = []
    for d in plan["designs"]:
        calls = design_calls(d, plan["shape"])
        total = sum(batch_parts(rates, table, plan["batch"], calls))
        tokens = sum(n + h + c for n, h, c in calls)
        rows.append((d["name"], len(calls), tokens, total))
    rows.sort(key=lambda r: r[3])
    cheapest = rows[0][3]
    for name, ncalls, tokens, joules in rows:
        print(name, ncalls, tokens, joules, joules / 3600, joules / cheapest)


# ---- stage 12
def wilson(passed, total):
    z = 1.96
    n = total
    p = passed / total
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def read_results(path):
    return [(n, int(p), int(t), float(j)) for n, p, t, j in lines_of(path)]


def cmd_quality(path):
    for name, passed, total, joules in read_results(path):
        rate = passed / total
        low, high = wilson(passed, total)
        per = joules / rate if passed > 0 else "none"
        print(name, rate, low, high, per)


# ---- stage 13
def cmd_choose(target, path):
    target = float(target)
    ds = []
    for name, passed, total, joules in read_results(path):
        ds.append({"name": name, "rate": passed / total, "low": wilson(passed, total)[0], "j": joules})

    def beats(a, b):
        return a["j"] <= b["j"] and a["rate"] >= b["rate"] and (a["j"] < b["j"] or a["rate"] > b["rate"])

    kept = [d for d in ds if not any(beats(o, d) for o in ds if o is not d)]
    kept = list({(d["j"], d["rate"]): d for d in kept}.values())
    kept.sort(key=lambda d: d["j"])
    for d in kept:
        print("keep", d["name"])
    ok = [d for d in ds if d["rate"] >= target]
    if ok:
        best = min(ok, key=lambda d: (d["j"], -d["rate"]))
        print("pick", best["name"])
        print("sure", "yes" if best["low"] >= target else "no")
    else:
        print("pick none")
        print("sure no")


def cmd_trial(path):
    looks = (25, 50, 100)
    for tasks, new, old in lines_of(path):
        tasks, lead, noise = int(tasks), int(new) - int(old), math.sqrt(int(new) + int(old))
        if tasks and noise and lead >= 2 * noise:
            print("ship")
        elif tasks >= looks[-1] or lead < noise / 2:
            print("stay")
        else:
            print("test", next(x for x in looks if x > tasks) - tasks)


def main(argv):
    cmd, args = argv[0], argv[1:]
    if cmd == "measure":
        cmd_measure(*args)
    elif cmd == "context":
        cmd_context(int(args[0]), int(args[1]))
    elif cmd == "call":
        cmd_call(args[0], int(args[1]), int(args[2]))
    elif cmd == "task":
        cmd_task(*args)
    elif cmd == "fit":
        cmd_fit(*args)
    elif cmd == "score":
        cmd_score(*args)
    elif cmd == "loop":
        cmd_loop(*args)
    elif cmd == "cache":
        cmd_cache(*args)
    elif cmd == "history":
        cmd_history(*args)
    elif cmd == "cache-energy":
        cmd_cache_energy(*args)
    elif cmd == "design":
        cmd_design(*args)
    elif cmd == "batch":
        cmd_batch(*args)
    elif cmd == "serve":
        cmd_serve(*args)
    elif cmd == "compare":
        cmd_compare(*args)
    elif cmd == "quality":
        cmd_quality(*args)
    elif cmd == "choose":
        cmd_choose(*args)
    elif cmd == "trial":
        cmd_trial(*args)
    else:
        sys.exit("unknown command " + cmd)


main(sys.argv[1:])
