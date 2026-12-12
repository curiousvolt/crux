"""Stage 3: damage. A cut or changed wal.log still starts, shows the undamaged part, and accepts new writes."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import kit  # noqa: E402
from crux_test import Fail  # noqa: E402


def make_log(ctx, folder, n):
    """Write n changes that each change the data. Returns (wal bytes, bounds, states, keys)."""
    rng = ctx.rng
    db = kit.Db(ctx, folder)
    bounds = [kit.wal_size(folder)]
    model, states, keys = {}, [{}], []
    try:
        for i in range(n):
            roll = rng.random()
            if roll < 0.2 and model:
                key = rng.choice(sorted(model))
                db.expect(f"DEL {key}", "OK")
                model.pop(key)
            elif roll < 0.4 and model:
                key = rng.choice(sorted(model))
                value = kit.rand_value(rng, 5, 30) + f" v{i}"
                db.expect(f"SET {key} {value}", "OK")
                model[key] = value
            else:
                key = f"key{i}." + kit.rand_key(rng, 3)
                value = kit.rand_value(rng, 3, 40) + f" #{i}"
                db.expect(f"SET {key} {value}", "OK")
                model[key] = value
                keys.append(key)
            bounds.append(kit.wal_size(folder))
            if bounds[-1] <= bounds[-2]:
                raise Fail("Each SET or DEL must add a record to wal.log before it answers OK.", "wal.log grows",
                           f"wal.log stayed at {bounds[-1]} bytes after change {i + 1}")
            states.append(dict(model))
    finally:
        db.kill()
    return (folder / "wal.log").read_bytes(), bounds, states, keys


def run(ctx):
    wal, bounds, states, keys = make_log(ctx, ctx.tmp / "source", 9)
    if len(wal) != bounds[-1]:
        raise Fail("wal.log changed in size after the program was stopped.", f"{bounds[-1]} bytes", f"{len(wal)} bytes")
    # sanity: the undamaged file gives the full data
    kit.damage_case(ctx, "whole", wal, [("after all changes", states[-1])], keys, "I did not damage wal.log at all.")
    kit.damage_suite(ctx, wal, bounds, states, keys, extra_cuts=14, extra_changes=12)
