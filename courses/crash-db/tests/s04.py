"""Stage 4: sync. Acknowledged data is on disk (fsync) before OK, so a power cut loses none of it."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import kit  # noqa: E402
from crux_test import Fail  # noqa: E402


def make_script(rng):
    script = []
    keys = [f"p{i}" for i in range(5)]
    for i in range(13):
        key = rng.choice(keys)
        if i > 3 and rng.random() < 0.2:
            script.append(f"DEL {key}")
        else:
            script.append(f"SET {key} " + kit.rand_value(rng, 10, 40) + f" {i}")
    script.append("GET p0")
    return script


def run(ctx):
    rng = ctx.rng
    script = make_script(rng)
    total, _ = kit.count_steps(ctx, "dry", script)
    if total == 0:
        # show what a power cut does, so the message can say it
        try:
            kit.crash_case(ctx, "nocall", script, 10 ** 6, "before", True)
        except Fail as fail:
            raise Fail("Your program never called `os.fsync`, so after a power cut (everything not synced is removed) "
                       "the data is gone. Call `os.fsync(file.fileno())` after writing and before you answer OK. "
                       + fail.message, fail.expected, fail.actual) from None
        raise Fail("Your program never called `os.fsync`. Data must be synced to the disk before OK.")
    steps = list(range(1, total + 1))
    if len(steps) > 22:
        steps = sorted(set(rng.sample(steps, 18)) | {1, 2, total - 1, total})
    cases = [(n, when) for n in steps for when in ("before", "after")] + [(10 ** 6, "before")]
    kit.parallel([lambda n=n, when=when: kit.crash_case(ctx, f"c{n}{when}", script, n, when, True)
                  for n, when in cases], workers=12)

    # ---- speed, against a real database: SQLite with its safest setting makes the same promise
    yours, theirs, ratio = kit.compare_with_sqlite(ctx)
    print(f"INFO durable writes per second (each SET synced before OK, one at a time): yours {yours:.0f}, "
          f"SQLite {theirs:.0f} (WAL, synchronous=FULL); ratio {ratio:.2f}", file=sys.stderr)
    if ratio < 0.6:
        raise Fail("Durable writes per second compared with SQLite, run with its safest setting (WAL mode, "
                   "synchronous=FULL) behind the same SET/GET/DEL protocol, on the same disk: 300 SETs, each waiting "
                   "for OK, median of 3 rounds.",
                   f"at least 0.6 times SQLite's {theirs:.0f} writes per second",
                   f"{yours:.0f} writes per second, {ratio:.2f} times SQLite's. One sync per SET is enough, and a second one halves the rate: look for "
                   "a second fsync, a file that is opened and closed for every command, or a whole file rewritten on "
                   "every write.")
