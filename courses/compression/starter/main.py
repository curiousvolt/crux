import sys


def freq(path):
    # Stage 1: print "byte count" for each byte value in the file.
    raise NotImplementedError("Stage 1 is yours to write")


def main():
    command, *args = sys.argv[1:]
    if command == "freq":
        freq(args[0])
    else:
        sys.exit(f"Unknown command: {command}")


if __name__ == "__main__":
    main()
