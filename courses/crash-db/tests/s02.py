"""Stage 2: log. Every change reaches DIR/wal.log before OK, the file only grows, a kill loses nothing."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import kit  # noqa: E402
from crux_test import Fail  # noqa: E402


def write_ops(rng, keys, n, big=False):
    """Random SET and DEL commands: (line, key, value or None)."""
    ops = []
    for _ in range(n):
        key = rng.choice(keys)
        if rng.random() < 0.25:
            ops.append((f"DEL {key}", key, None))
        else:
            value = kit.rand_value(rng, 900, 1000) if big and rng.random() < 0.3 else kit.rand_value(rng, 1, 50)
            ops.append((f"SET {key} {value}", key, value))
    return ops


def run(ctx):
    rng = ctx.rng
    folder = ctx.tmp / "db"
    keys = ["k" + kit.rand_key(rng, rng.randint(0, 3)) for _ in range(9)] + ["k", "k.1", "k-2"]
    keys = list(dict.fromkeys(keys))
    model = {}
    wal = folder / "wal.log"

    db = kit.Db(ctx, folder)
    last = kit.wal_size(folder)
    for cycle in range(6):
        for line, key, value in write_ops(rng, keys, rng.randint(8, 16), big=cycle == 3):
            existed = key in model
            db.expect(line, "OK")
            if value is None:
                model.pop(key, None)
            else:
                model[key] = value
            if not wal.exists():
                raise kit.Fail(f"After `{kit.clip(line, 60)}` answered OK, DIR/wal.log does not exist. Every change must "
                               "be added to the file DIR/wal.log before the answer OK.", "a file named wal.log in DIR",
                               "no such file")
            size = wal.stat().st_size
            must_grow = value is not None or existed
            if size < last or (must_grow and size == last):
                what = "became smaller" if size < last else "did not change"
                raise kit.Fail(f"I sent `{kit.clip(line, 60)}` and got OK, but DIR/wal.log {what} "
                               f"({last} bytes before, {size} after). The change must be written to the file "
                               "(and flushed from your program's buffer to the file) before you answer OK, and the "
                               "file may only grow.", f"more than {last} bytes", f"{size} bytes")
            last = size
        if cycle == 4:  # an orderly end of input, then a restart
            if db.finish() != 0:
                raise Fail("When its input ends, the program must stop with exit code 0.", "exit code 0", "another exit code")
        else:
            db.kill()  # right after OK, with no chance to clean up
        before = kit.wal_size(folder)
        if before < last:
            raise Fail(f"After the program ended, wal.log has {before} bytes but it had {last} when the last OK was given.")
        db = kit.Db(ctx, folder)
        after = kit.wal_size(folder)
        if after < before:
            raise Fail(f"Starting your program made wal.log smaller ({before} bytes before, {after} after). In this "
                       "stage the file may only grow.")
        got = db.state(keys)
        diff = kit.state_diff(got, model)
        if diff:
            raise Fail(f"I stopped your program (cycle {cycle + 1} of 6) right after it answered OK, then started it "
                       f"again. A change was lost or wrong: {diff}. Recent commands: {kit.tail(db.hist)}",
                       f"all {len(model)} keys as they were", diff)
        last = after
        db.hist.clear()
    # a restart with no change at all keeps the data too
    db.kill()
    db = kit.Db(ctx, folder)
    diff = kit.state_diff(db.state(keys), model)
    if diff:
        raise Fail(f"After one more restart without any change: {diff}.")
    db.kill()
