import sys


def measure(path):
    # Stage 1: print the joules used above idle, one number per line of the file.
    raise NotImplementedError("Stage 1 is yours to write")


def main():
    command, *args = sys.argv[1:]
    if command == "measure":
        measure(args[0])
    else:
        sys.exit(f"Unknown command: {command}")


if __name__ == "__main__":
    main()
