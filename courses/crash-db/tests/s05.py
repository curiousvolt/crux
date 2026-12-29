"""Stage 5: atomic. BEGIN, COMMIT, ROLLBACK: after any crash, cut or damage, all or none of a transaction."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import kit  # noqa: E402
from crux_test import Fail  # noqa: E402


def directed(ctx):
    folder = ctx.tmp / "direct"
    db = kit.Db(ctx, folder)
    db.expect("SET a 1", "OK")
    db.expect("SET d old", "OK")
    # a transaction sees its own changes and can be rolled back
    db.expect("BEGIN", "OK")
    db.expect("SET a 2", "OK")
    db.expect("SET b 3", "OK")
    db.expect("DEL d", "OK")
    db.expect("GET a", "VALUE 2")
    db.expect("GET b", "VALUE 3")
    db.expect("GET d", "NONE")
    db.expect("ROLLBACK", "OK")
    db.expect("GET a", "VALUE 1")
    db.expect("GET b", "NONE")
    db.expect("GET d", "VALUE old")
    # errors change nothing
    db.expect_err("COMMIT")
    db.expect_err("ROLLBACK")
    db.expect("BEGIN", "OK")
    db.expect("SET c 5", "OK")
    db.expect_err("BEGIN")  # still in the first transaction, which stays open
    db.expect_err("SET bad/key 1")  # a bad command does not end the transaction
    db.expect("SET e 6", "OK")
    db.expect("COMMIT", "OK")
    db.expect("GET c", "VALUE 5")
    db.expect("GET e", "VALUE 6")
    db.expect_err("COMMIT")
    db.expect("BEGIN", "OK")
    db.expect("COMMIT", "OK")  # an empty transaction
    # a transaction in progress is not there after a kill; a committed one is
    db.expect("BEGIN", "OK")
    db.expect("SET lost1 x", "OK")
    db.expect("SET a 99", "OK")
    db.expect("DEL c", "OK")
    db.kill()
    db = kit.Db(ctx, folder)
    keys = ["a", "b", "c", "d", "e", "lost1", "lost2", "kept1", "kept2", "after"]
    want = {"a": "1", "c": "5", "d": "old", "e": "6"}
    diff = kit.state_diff(db.state(keys), want)
    if diff:
        raise Fail("I started a transaction (BEGIN, then SET and DEL, all answered OK), stopped your program before "
                   f"COMMIT and started it again. The changes of a transaction that was not committed must be gone: {diff}.")
    db.expect("SET after fine", "OK")  # a write right after the lost transaction
    db.expect("BEGIN", "OK")
    db.expect("SET kept1 y", "OK")
    db.expect("DEL a", "OK")
    db.expect("SET kept2 z", "OK")
    db.expect("COMMIT", "OK")
    db.kill()
    db = kit.Db(ctx, folder)
    want = {"c": "5", "d": "old", "e": "6", "after": "fine", "kept1": "y", "kept2": "z"}
    diff = kit.state_diff(db.state(keys), want)
    if diff:
        raise Fail("After a lost (uncommitted) transaction I wrote `SET after fine` and committed a new transaction "
                   f"(COMMIT answered OK), then stopped and restarted your program: {diff}. Both must be there, and "
                   "nothing of the lost transaction.")
    # the end of input inside a transaction drops it, with exit code 0
    db.expect("BEGIN", "OK")
    db.expect("SET gone1 1", "OK")
    db.expect("DEL kept1", "OK")
    if db.finish() != 0:
        raise Fail("When its input ends inside a transaction the program must still stop with exit code 0.",
                   "exit code 0", "another exit code")
    db = kit.Db(ctx, folder)
    diff = kit.state_diff(db.state(keys + ["gone1"]), want)
    if diff:
        raise Fail(f"The input ended inside a transaction. That transaction must be dropped: {diff}.")
    db.kill()


def random_run(ctx):
    rng = ctx.rng
    folder = ctx.tmp / "random"
    keys = ["m" + str(i) for i in range(6)]
    model, txn = {}, None
    db = kit.Db(ctx, folder)
    for step in range(220):
        roll = rng.random()
        key = rng.choice(keys)
        if roll < 0.12:
            if txn is None:
                db.expect("BEGIN", "OK")
                txn = dict(model)
            else:
                db.expect_err("BEGIN")
        elif roll < 0.22:
            if txn is None:
                db.expect_err("COMMIT")
            else:
                db.expect("COMMIT", "OK")
                model, txn = txn, None
        elif roll < 0.30:
            if txn is None:
                db.expect_err("ROLLBACK")
            else:
                db.expect("ROLLBACK", "OK")
                txn = None
        elif roll < 0.55:
            value = kit.rand_value(rng, 1, 25)
            db.expect(f"SET {key} {value}", "OK")
            (txn if txn is not None else model)[key] = value
        elif roll < 0.62:
            db.expect(f"DEL {key}", "OK")
            (txn if txn is not None else model).pop(key, None)
        elif roll < 0.67:  # stop without warning; only committed data is kept
            db.kill()
            txn = None
            db = kit.Db(ctx, folder)
            diff = kit.state_diff(db.state(keys), model)
            if diff:
                raise Fail(f"After stopping your program and starting it again, the data is wrong: {diff}. "
                           f"Recent commands: {kit.tail(db.hist)}")
        else:
            cur = txn if txn is not None else model
            db.expect(f"GET {key}", f"VALUE {cur[key]}" if key in cur else "NONE")
    db.kill()


TXN_MAX_SYNCS = 3   # disk syncs one COMMIT may cost, however many changes it holds (see the lesson)
TXN_FLOOR_SYNCS = 1  # the least: one sync makes the whole transaction durable


def commit_syncs(ctx, changes):
    """Count the disk syncs that one COMMIT of this many SETs costs. The same script without the transaction is run
    first, and the difference is the cost of the transaction (startup syncs cancel out)."""
    def run_and_count(name, script):
        log = ctx.tmp / f"syncs-{name}-{changes}.txt"
        answers, died = kit.run_script(ctx, ctx.tmp / f"txn-{name}-{changes}", script, sync_log=log)
        if died or answers != ["OK"] * len(script):
            wrong = next((c for c, a in zip(script, answers) if a != "OK"), script[len(answers)] if len(answers) < len(script) else None)
            raise Fail(f"Your program did not answer OK to `{wrong}` in a plain run of commands, so the sync count "
                       "cannot be measured.", "OK for every command", " / ".join(answers) or "no answer")
        return sum(1 for line in log.read_text().splitlines() if line.startswith("sync ")) if log.exists() else 0
    plain = run_and_count("plain", ["SET a 1"])
    txn = run_and_count("txn", ["SET a 1", "BEGIN"] + [f"SET b{i} {i}" for i in range(changes)] + ["COMMIT"])
    used = txn - plain
    if used < TXN_FLOOR_SYNCS:
        raise Fail(f"A COMMIT of {changes} SETs answered OK without a disk sync. A power cut right after that OK would "
                   "lose the transaction.", "at least 1 sync before OK", f"{used} syncs")
    ctx.measure(f"syncs for a COMMIT of {changes} SETs", used, "syncs", TXN_FLOOR_SYNCS, TXN_MAX_SYNCS,
                think="Each sync makes the client wait for the disk. Which of them does the promise need?")


def run(ctx):
    directed(ctx)
    commit_syncs(ctx, 3)
    commit_syncs(ctx, 30)
    random_run(ctx)
    rng = ctx.rng

    # damage in a log of single changes and committed transactions: all or none of each transaction
    folder = ctx.tmp / "source"
    db = kit.Db(ctx, folder)
    bounds = [kit.wal_size(folder)]
    model, states, keys = {}, [{}], []
    try:
        for unit in range(8):
            if unit % 2 == 0:
                key = f"s{unit}"
                value = kit.rand_value(rng, 5, 30) + f" #{unit}"
                db.expect(f"SET {key} {value}", "OK")
                model[key] = value
                keys.append(key)
            else:
                db.expect("BEGIN", "OK")
                for j in range(rng.randint(2, 4)):
                    key = f"t{unit}.{j}"
                    value = kit.rand_value(rng, 5, 30) + f" #{unit}.{j}"
                    db.expect(f"SET {key} {value}", "OK")
                    model[key] = value
                    keys.append(key)
                if unit > 2:
                    victim = rng.choice(sorted(k for k in model if k != keys[-1]))
                    db.expect(f"DEL {victim}", "OK")
                    model.pop(victim)
                db.expect("COMMIT", "OK")
            bounds.append(kit.wal_size(folder))
            if bounds[-1] <= bounds[-2]:
                raise Fail("A SET, or a COMMIT, must have added to wal.log before its OK.", "wal.log grows",
                           f"wal.log stayed at {bounds[-1]} bytes")
            states.append(dict(model))
    finally:
        db.kill()
    wal = (folder / "wal.log").read_bytes()
    kit.damage_suite(ctx, wal, bounds, states, keys, extra_cuts=14, extra_changes=14, unit="step")

    # crashes at every disk step, with and without a power cut
    script = ["SET a 1 one", "BEGIN", "SET b 2 two", "SET c 3 three", "DEL a", "COMMIT", "SET d 4 four", "BEGIN",
              "SET e 5 five", "SET f 6 six", "ROLLBACK", "BEGIN", "SET g 7 seven", "DEL b", "SET a 8 eight", "COMMIT",
              "SET h 9 nine", "GET a"]
    total, _ = kit.count_steps(ctx, "dry", script)
    steps = list(range(1, total + 1))
    cases = [(n, when, power) for n in steps for when in ("before", "after") for power in (False, True)]
    kit.parallel([lambda n=n, when=when, power=power: kit.crash_case(ctx, f"c{n}{when}{int(power)}", script, n, when, power)
                  for n, when, power in cases], workers=12)
