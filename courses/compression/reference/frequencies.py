"""Stage 1: count how often each byte value appears."""
import sys


def count_bytes(data):
    """Return a list of 256 counts, one per byte value."""
    counts = [0] * 256
    for byte in data:
        counts[byte] += 1
    return counts


def run_freq(args):
    data = open(args[0], "rb").read()
    counts = count_bytes(data)
    for byte, count in enumerate(counts):
        if count > 0:
            sys.stdout.write(f"{byte} {count}\n")
