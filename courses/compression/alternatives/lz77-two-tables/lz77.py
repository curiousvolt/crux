"""Stage 6: LZ77, replacing repeated text with (length, distance) pointers.

A token is ("L", byte) for a literal or ("M", length, distance) for a match.
"""
import sys

MIN_MATCH = 3
MAX_MATCH = 258
WINDOW = 32768
LONG_GROUP = 8


def find_tokens(data):
    size = len(data)
    # The latest position of each group of 3 bytes, and of each group of 8 bytes. Older positions are forgotten.
    latest_short = {}
    latest_long = {}

    def remember(pos):
        latest_short[data[pos:pos + MIN_MATCH]] = pos
        latest_long[data[pos:pos + LONG_GROUP]] = pos

    tokens = []
    pos = 0
    while pos < size:
        # A place where 8 bytes agree is worth more than a nearer one where 3 agree, so it goes first.
        candidate = latest_long.get(data[pos:pos + LONG_GROUP], -1)
        if candidate < 0 or pos - candidate > WINDOW:
            candidate = latest_short.get(data[pos:pos + MIN_MATCH], -1)
        length = 0
        if candidate >= 0 and pos - candidate <= WINDOW:
            longest_possible = min(MAX_MATCH, size - pos)
            while length < longest_possible and data[candidate + length] == data[pos + length]:
                length += 1

        if length >= MIN_MATCH:
            tokens.append(("M", length, pos - candidate))
            step = length
        else:
            tokens.append(("L", data[pos]))
            step = 1
        for i in range(pos, pos + step):
            remember(i)
        pos += step
    return tokens


def run_lz77(args):
    data = open(args[0], "rb").read()
    lines = []
    for token in find_tokens(data):
        lines.append(" ".join(str(part) for part in token))
    if lines:
        sys.stdout.write("\n".join(lines) + "\n")
