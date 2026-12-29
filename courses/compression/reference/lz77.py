"""Stage 6: LZ77, replacing repeated text with (length, distance) pointers.

A token is ("L", byte) for a literal or ("M", length, distance) for a match.
"""
import sys

MIN_MATCH = 3
MAX_MATCH = 258
WINDOW = 32768
MAX_TRIES = 16  # how many earlier places to compare with; more finds longer matches and costs more steps


def find_tokens(data):
    size = len(data)
    # head[key] is the latest position whose next three bytes are `key`.
    # before[pos] is the position before it with the same three bytes.
    head = {}
    before = [-1] * size

    def remember(pos):
        if pos + 2 < size:
            key = (data[pos] << 16) | (data[pos + 1] << 8) | data[pos + 2]
            before[pos] = head.get(key, -1)
            head[key] = pos

    tokens = []
    pos = 0
    while pos < size:
        best_length = 0
        best_distance = 0
        if pos + 2 < size:
            key = (data[pos] << 16) | (data[pos + 1] << 8) | data[pos + 2]
            candidate = head.get(key, -1)
            longest_possible = min(MAX_MATCH, size - pos)
            tries = MAX_TRIES
            while candidate >= 0 and pos - candidate <= WINDOW and tries > 0:
                # Skip candidates that cannot beat the best one so far.
                if best_length == 0 or data[candidate + best_length] == data[pos + best_length]:
                    length = 0
                    while (length < longest_possible
                           and data[candidate + length] == data[pos + length]):
                        length += 1
                    if length > best_length:
                        best_length = length
                        best_distance = pos - candidate
                        if length == longest_possible:
                            break
                candidate = before[candidate]
                tries -= 1

        if best_length >= MIN_MATCH:
            tokens.append(("M", best_length, best_distance))
            step = best_length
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
