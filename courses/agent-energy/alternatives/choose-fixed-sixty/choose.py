"""Stages 12 and 13: weigh the quality of designs against their energy, and decide how long to test."""
from math import sqrt

Z = 1.96  # 95 percent


def read_results(path):
    """(name, passed, total, joules) for each design."""
    with open(path, encoding="utf-8") as file:
        rows = [line.split() for line in file if line.strip()]
    return [(name, int(passed), int(total), float(joules)) for name, passed, total, joules in rows]


def likely_range(passed, total):
    """The Wilson range: which true success rates fit this result."""
    p = passed / total
    shrink = 1 + Z * Z / total
    centre = (p + Z * Z / (2 * total)) / shrink
    half = Z * sqrt(p * (1 - p) / total + Z * Z / (4 * total * total)) / shrink
    return max(0.0, centre - half), min(1.0, centre + half)


def run_quality(args):
    for name, passed, total, joules in read_results(args[0]):
        low, high = likely_range(passed, total)
        print(name, passed / total, low, high, joules * total / passed if passed else "none")


def beats(a, b):
    """a and b are (joules, rate)."""
    return a[0] <= b[0] and a[1] >= b[1] and a != b


def run_choose(args):
    target = float(args[0])
    designs = {name: (joules, passed / total, likely_range(passed, total)[0])
               for name, passed, total, joules in read_results(args[1])}
    cheapest_first = sorted(designs, key=lambda n: (designs[n][0], -designs[n][1]))
    for name in cheapest_first:
        if not any(beats(other[:2], designs[name][:2]) for other in designs.values()):
            print("keep", name)
    good = [name for name in cheapest_first if designs[name][1] >= target]
    print("pick", good[0] if good else "none")
    print("sure", "yes" if good and designs[good[0]][2] >= target else "no")


TASKS = 60  # decided before the test, and the marks are looked at only once


def verdict(tasks, new_only, old_only):
    """What to do after this many tasks. Tasks that both designs got right, or both wrong, say nothing."""
    if tasks < TASKS:
        return f"test {TASKS - tasks}"
    # by luck alone the lead is about as big as this root, and only once in twenty 1.65 times as big
    return "ship" if new_only - old_only > 1.65 * sqrt(new_only + old_only) else "stay"


def run_trial(args):
    with open(args[0], encoding="utf-8") as file:
        for line in file:
            if line.strip():
                print(verdict(*map(int, line.split())))
