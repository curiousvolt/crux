"""Command dispatch only. Each command lives in the module for its stage."""
import sys

from bars import run_bars
from event_loop import run_event_loop
from metrics import run_metrics

COMMANDS = {
    "bars": run_bars,
    "metrics": run_metrics,
    "run": run_event_loop,
}


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        print("usage: main.py COMMAND ARGS...  commands: " + " ".join(COMMANDS), file=sys.stderr)
        return 2
    try:
        COMMANDS[sys.argv[1]](sys.argv[2:])
    except (ValueError, KeyError, OSError, IndexError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
