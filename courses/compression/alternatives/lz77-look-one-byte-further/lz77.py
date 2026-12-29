"""Stage 6: LZ77, replacing repeated text with (length, distance) pointers.

A token is ("L", byte) for a literal or ("M", length, distance) for a match.
"""
import sys

MIN_MATCH = 3
MAX_MATCH = 258
WINDOW = 32768
MAX_TRIES = 16     # how many earlier places to compare with
GOOD_ENOUGH = 32   # a match of this length is used without a second search


def find_tokens(data):
    size = len(data)
    # head[key] is the latest position whose next three bytes are `key`.
    # before[pos] is the position before it with the same three bytes.
    head = {}
    before = [-1] * size

    def remember(pos):
        if pos + 2 < size:
            key = data[pos:pos + 3]
            before[pos] = head.get(key, -1)
            head[key] = pos

    def longest_match(pos, length_to_beat):
        """The longest match at pos as (length, distance), or (0, 0) if none is longer than length_to_beat."""
        best_length = length_to_beat
        best_distance = 0
        candidate = head.get(data[pos:pos + 3], -1) if pos + 2 < size else -1
        longest_possible = min(MAX_MATCH, size - pos)
        tries = MAX_TRIES
        while candidate >= 0 and pos - candidate <= WINDOW and tries > 0 and best_length < longest_possible:
            # Skip candidates that cannot beat the best one so far.
            if data[candidate + best_length] == data[pos + best_length]:
                length = 0
                while (length < longest_possible
                       and data[candidate + length] == data[pos + length]):
                    length += 1
                if length > best_length:
                    best_length = length
                    best_distance = pos - candidate
            candidate = before[candidate]
            tries -= 1
        return (best_length, best_distance) if best_distance > 0 else (0, 0)

    tokens = []
    pos = 0
    length, distance = longest_match(0, MIN_MATCH - 1)
    while pos < size:
        remember(pos)
        # Before a match is used, look one byte further. If a longer match starts there, this byte becomes a literal.
        next_length, next_distance = 0, 0
        if length < GOOD_ENOUGH:
            next_length, next_distance = longest_match(pos + 1, max(length, MIN_MATCH - 1))
        if length == 0 or next_length > length:
            tokens.append(("L", data[pos]))
            pos += 1
            length, distance = next_length, next_distance
        else:
            tokens.append(("M", length, distance))
            for i in range(pos + 1, pos + length):
                remember(i)
            pos += length
            length, distance = longest_match(pos, MIN_MATCH - 1)
    return tokens


def run_lz77(args):
    data = open(args[0], "rb").read()
    lines = []
    for token in find_tokens(data):
        lines.append(" ".join(str(part) for part in token))
    if lines:
        sys.stdout.write("\n".join(lines) + "\n")
