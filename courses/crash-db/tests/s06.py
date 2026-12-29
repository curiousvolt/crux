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



DISK_LIMIT = 5       # decision: DIR may hold this many times the live records, at its largest moment
WRITTEN_LIMIT = 2.5  # decision: the program may write this many times the records the client sent
SMALL_LOG = 8192     # bytes allowed on top, so that a small log can be left alone


def sizes(ctx, name, script):
    """Run a script and return (bytes written, largest size of DIR), both seen at the disk syncs."""
    base = ctx.tmp / name
    base.mkdir()
    folder, log = base / "db", base / "sizes.txt"
    env = kit.fault_env(base / "sync.log") | {"CRUX_SIZE_LOG": str(log), "CRUX_SIZE_DIR": str(folder)}
    db = kit.Db(ctx, folder, env=env)
    try:
        for line in script:
            db.expect(line, "OK")
    finally:
        db.kill()
    last, written, peak = {}, 0, 0
    for line in log.read_text("ascii").splitlines() if log.exists() else []:
        file_id, size, total = map(int, line.split())
        before = last.get(file_id, 0)
        written += size - before if size >= before else size  # a file that shrank was written again from the start
        last[file_id] = size
        peak = max(peak, total)
    return written, peak


def auto_compact(ctx, name, keys, sets, value_size):
    """Decision: when to compact without being told. Two costs pull against each other: the largest size of DIR, and
    the bytes written. Both are compared with the learner's own record size, so any log layout is judged fairly."""
    rng = ctx.rng
    names = [f"key{i:03d}" for i in range(keys)]
    value = lambda: kit.rand_value(rng, *value_size)  # noqa: E731
    plain = [f"SET {names[i % keys]} {value()}" for i in range(40)]  # too small to compact: shows the size of a record
    record = sizes(ctx, name + "-record", plain)[0] / len(plain)
    script = [f"SET {k} {value()}" for k in names]
    script += [f"SET {rng.choice(names)} {value()}" for _ in range(sets - keys)]
    written, peak = sizes(ctx, name, script)
    live, sent = round(record * keys), round(record * sets)
    if written < sent / 2:
        raise Fail(f"I sent {sets} SETs, about {sent} bytes of records, and your program answered OK to each. Only "
                   f"{written} bytes were on the disk at its syncs. Every change must be synced before its OK.",
                   f"about {sent} bytes or more", f"{written} bytes")
    size = f"{keys} keys, {value_size[0]} to {value_size[1]} characters"
    # value sizes are random, so a run can be a little under the average: never report less than the floor
    ctx.measure(f"disk at its largest ({size})", max(peak, live), "bytes", live, round(DISK_LIMIT * live + SMALL_LOG),
                think="The largest moment is during a compaction. What is on the disk then?")
    ctx.measure(f"written in total ({size})", max(written, sent), "bytes", sent, round(WRITTEN_LIMIT * sent),
                think="Each compaction writes every live record again. How many writes pay for one compaction?")


def run(ctx):
    rng = ctx.rng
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
    auto_compact(ctx, "few", 40, 600, (20, 60))
    auto_compact(ctx, "many", 400, 3200, (1, 3))
