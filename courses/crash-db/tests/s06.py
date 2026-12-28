"""Stage 6: compact. COMPACT shrinks storage; a crash or power cut at any step of it loses nothing."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import kit  # noqa: E402
from crux_test import Fail  # noqa: E402


def live_bytes(model):
    return sum(len(k) + len(v) for k, v in model.items())


def check_size(db, folder, model, when):
    size = kit.folder_bytes(folder)
    limit = 4 * live_bytes(model) + 4096
    if size > limit:
        raise Fail(f"{when} all files in DIR together are {size} bytes, but the live keys and values are only "
                   f"{live_bytes(model)} bytes. After COMPACT the files together may be at most 4 times that plus 4096 "
                   f"= {limit} bytes: old versions of values must take no space. (Files in DIR: "
                   f"{', '.join(p.name + ' ' + str(p.stat().st_size) for p in sorted(folder.rglob('*')) if p.is_file())})",
                   f"at most {limit} bytes", f"{size} bytes")


AUTO_MAX_COMPACTIONS = 6  # decision limit: compactions the program may do on its own in the run below


def auto_compact(ctx):
    """Decision: when to compact on its own. 300 SETs on 40 keys, and no COMPACT command at all. Two limits:
    the files in DIR must stay within 4 times the live data plus 4096 bytes, and the program may compact on its
    own at most 6 times. A compaction is a `replace` step in the disk log (the fault hook records it)."""
    rng = ctx.rng
    folder = ctx.tmp / "auto"
    keys = [f"key{i:02d}" for i in range(40)]
    script, model, written = [], {}, 0
    for _ in range(300):
        key = rng.choice(keys)
        value = kit.rand_value(rng, 20, 60)
        script.append(f"SET {key} {value}")
        model[key] = value
        written += len(key) + len(value)
    log = ctx.tmp / "auto-steps.txt"
    answers, died = kit.run_script(ctx, folder, script, sync_log=log)
    if died or answers != ["OK"] * len(script):
        raise Fail("Your program did not answer OK to every SET in a plain run.", "OK for every SET",
                   " / ".join(sorted(set(answers))) or "no answer")
    compactions = sum(1 for line in log.read_text().splitlines() if line == "replace") if log.exists() else 0
    live = sum(len(k) + len(v) for k, v in model.items())
    limit_size = 4 * live + 4096
    floor = -(-written // (limit_size - live))  # ceiling: the fewest compactions that keep the files under the limit
    size = kit.folder_bytes(folder)
    kit.report("bytes in DIR at the end", size, "bytes", limit_size, live)
    kit.report("compactions the program did on its own", compactions, "compactions", AUTO_MAX_COMPACTIONS, floor)
    if size > limit_size:
        raise Fail(f"After 300 SETs and no COMPACT command, the files in DIR were {size} bytes. The live keys and values "
                   f"are {live} bytes. Without a COMPACT command the program must compact on its own, before the files "
                   f"pass {limit_size} bytes.", f"at most {limit_size} bytes", f"{size} bytes")
    if compactions > AUTO_MAX_COMPACTIONS:
        raise Fail(f"Your program compacted {compactions} times on its own during 300 SETs. The limit is "
                   f"{AUTO_MAX_COMPACTIONS}. Each compaction rewrites all the live data, so it is not free.",
                   f"at most {AUTO_MAX_COMPACTIONS} compactions", f"{compactions} compactions")


def run(ctx):
    rng = ctx.rng
    auto_compact(ctx)
    folder = ctx.tmp / "big"
    keys = [f"key{i:02d}" for i in range(40)]
    model = {}
    db = kit.Db(ctx, folder)
    db.expect("COMPACT", "OK")  # on an empty database
    for cycle in range(4):
        for round_ in range(10):
            for key in keys:
                if rng.random() < 0.8:
                    value = kit.rand_value(rng, 20, 60)
                    db.expect(f"SET {key} {value}", "OK")
                    model[key] = value
                else:
                    db.expect(f"DEL {key}", "OK")
                    model.pop(key, None)
        before = kit.folder_bytes(folder)
        db.expect("COMPACT", "OK")
        after = kit.folder_bytes(folder)
        check_size(db, folder, model, f"I wrote many versions of {len(keys)} keys ({before} bytes in DIR) and sent COMPACT; "
                                      f"afterwards")
        diff = kit.state_diff(db.state(keys), model)
        if diff:
            raise Fail(f"COMPACT changed the data: {diff}.")
        # writing works, a restart keeps everything
        for key in rng.sample(keys, 6):
            value = kit.rand_value(rng, 20, 40)
            db.expect(f"SET {key} {value}", "OK")
            model[key] = value
        db.kill()
        db = kit.Db(ctx, folder)
        diff = kit.state_diff(db.state(keys), model)
        if diff:
            raise Fail(f"After COMPACT, some more writes and a restart, the data is wrong: {diff}.")
    # COMPACT inside a transaction is refused and changes nothing
    db.expect("BEGIN", "OK")
    db.expect("SET inside 1 transaction", "OK")
    db.expect_err("COMPACT")
    db.expect("GET inside", "VALUE 1 transaction")
    db.expect("COMMIT", "OK")
    model["inside"] = "1 transaction"
    # everything deleted: the files shrink to almost nothing
    for key in list(model):
        db.expect(f"DEL {key}", "OK")
    model.clear()
    db.expect("COMPACT", "OK")
    check_size(db, folder, model, "I deleted every key and sent COMPACT; afterwards")
    db.kill()
    db = kit.Db(ctx, folder)
    if db.state(keys + ["inside"]):
        raise Fail("After deleting every key, COMPACT and a restart, some data came back.")
    db.kill()

    # a crash or a power cut at every disk step of COMPACT
    script = []
    for i in range(7):
        script.append(f"SET k{i % 4} " + kit.rand_value(rng, 20, 40) + f" {i}")
    script += ["DEL k1", "COMPACT", "SET k2 " + kit.rand_value(rng, 20, 40) + " after", "SET k9 " + kit.rand_value(rng, 20, 40),
               "DEL k0", "COMPACT", "SET k0 " + kit.rand_value(rng, 20, 40) + " last", "GET k0"]
    first_compact = script.index("COMPACT")
    total, marks = kit.count_steps(ctx, "dry", script, marks={first_compact})
    start = marks[first_compact]
    steps = list(range(start + 1, total + 2))
    cases = []
    for n in steps:
        for when in ("before", "after"):
            for power in (False, True):
                cases.append((n, when, power, (n + int(power)) % 2 == 0))
    kit.parallel([lambda c=c: kit.crash_case(ctx, f"c{c[0]}{c[1]}{int(c[2])}", script, c[0], c[1], c[2],
                                             compact_after=c[3]) for c in cases], workers=12)
