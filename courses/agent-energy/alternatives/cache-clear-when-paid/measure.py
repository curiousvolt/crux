"""Stage 1: energy of a call above idle, from a GPU energy counter."""


def call_joules(before_mj, after_mj, seconds, idle_watts):
    used = (after_mj - before_mj) / 1000
    return max(0.0, used - idle_watts * seconds)


def run_measure(args):
    for line in open(args[0], encoding="utf-8"):
        if line.strip():
            print(call_joules(*map(float, line.split())))
