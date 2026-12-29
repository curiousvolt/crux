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

    syncs_per_set(ctx)


SYNC_MAX_PER_SET = 1  # disk syncs one SET may cost (see the lesson)
SYNC_FLOOR_PER_SET = 1  # the least: each SET is synced once before OK
SYNC_SETS = 50


def syncs_per_set(ctx):
    """Count the disk syncs that each SET costs. A run of one SET is the baseline, so startup syncs cancel out."""
    def run_and_count(name, count):
        log = ctx.tmp / f"syncs4-{name}.txt"
        script = [f"SET k{i} v{i}" for i in range(count)]
        answers, died = kit.run_script(ctx, ctx.tmp / f"sets4-{name}", script, sync_log=log)
        if died or answers != ["OK"] * len(script):
            wrong = next((c for c, a in zip(script, answers) if a != "OK"), script[len(answers)] if len(answers) < len(script) else None)
            raise Fail(f"Your program did not answer OK to `{wrong}`, so the sync count cannot be measured.",
                       "OK for every command", " / ".join(answers) or "no answer")
        return sum(1 for line in log.read_text().splitlines() if line.startswith("sync ")) if log.exists() else 0
    base = run_and_count("one", 1)
    many = run_and_count("many", SYNC_SETS)
    per_set = (many - base) / (SYNC_SETS - 1)
    if per_set < SYNC_FLOOR_PER_SET:
        raise Fail(f"{SYNC_SETS} SETs were answered OK with {per_set:g} disk syncs each. A power cut right after an OK "
                   "would lose that change.", "at least 1 sync before each OK", f"{per_set:g} syncs per SET")
    ctx.measure("disk syncs for one SET", round(per_set, 2), "syncs", SYNC_FLOOR_PER_SET, SYNC_MAX_PER_SET,
                think="Each sync waits for the disk. Count the syncs your design makes for one SET.")
