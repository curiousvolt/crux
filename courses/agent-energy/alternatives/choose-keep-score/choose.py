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


NIGHT = 12  # tasks between two looks
MOST = 200  # tasks in the test set


def verdict(tasks, new_only, old_only):
    """What to do after this many tasks. The score is a bet that starts at 1. With a useless design a win and a loss
    are equally likely, so on average it stays at 1, and it reaches 16 at most once in 16 tests, however often we look."""
    score = 1.5 ** new_only * 0.5 ** old_only
    if score >= 16:
        return "ship"
    if score <= 0.2 or tasks == MOST:
        return "stay"
    return f"test {min(NIGHT, MOST - tasks)}"


def run_trial(args):
    with open(args[0], encoding="utf-8") as file:
        for line in file:
            if line.strip():
                print(verdict(*map(int, line.split())))
