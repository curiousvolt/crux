import sys


def bars(path):
    # Stage 1: clean the OHLCV CSV and print valid rows sorted by date.
    raise NotImplementedError("Stage 1 is yours to write")


def main():
    if len(sys.argv) < 2:
        sys.exit("usage: main.py COMMAND ARGS...")
    command, *args = sys.argv[1:]
    if command == "bars":
        bars(args[0])
    else:
        sys.exit(f"Unknown command: {command}")


if __name__ == "__main__":
    main()
