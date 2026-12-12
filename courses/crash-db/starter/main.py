import sys


def serve(folder):
    # Stage 1: print READY, then answer one line for each command on standard input.
    raise NotImplementedError("Stage 1 is yours to write")


def main():
    command, *args = sys.argv[1:]
    if command == "serve":
        serve(args[0])
    else:
        sys.exit(f"Unknown command: {command}")


if __name__ == "__main__":
    main()
