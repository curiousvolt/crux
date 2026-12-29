"""Stage 4: turn code lengths into actual codes (RFC 1951, section 3.2.2)."""
import sys


def assign_codes(lengths):
    """lengths: list where lengths[symbol] is the code length (0 = unused).

    Returns a list with the code number for each symbol. Shorter codes come
    first; codes of the same length are handed out in symbol order.
    """
    max_length = max(lengths, default=0)
    length_counts = [0] * (max_length + 1)
    for length in lengths:
        if length > 0:
            length_counts[length] += 1

    # The first code of each length starts just after the last code of the
    # previous length, shifted left by one bit.
    next_code = [0] * (max_length + 1)
    code = 0
    for length in range(1, max_length + 1):
        code = (code + length_counts[length - 1]) << 1
        next_code[length] = code

    codes = [0] * len(lengths)
    for symbol, length in enumerate(lengths):
        if length > 0:
            codes[symbol] = next_code[length]
            next_code[length] += 1
    return codes


def read_pairs(path):
    """Read lines of 'a b' as a list of (int, int)."""
    pairs = []
    for line in open(path, "rb").read().decode("ascii").splitlines():
        if line.strip():
            a, b = line.split()
            pairs.append((int(a), int(b)))
    return pairs


def run_codes(args):
    pairs = read_pairs(args[0])
    lengths = [0] * (max((s for s, _ in pairs), default=-1) + 1)
    for symbol, length in pairs:
        lengths[symbol] = length
    codes = assign_codes(lengths)
    for symbol, length in enumerate(lengths):
        if length > 0:
            sys.stdout.write(f"{symbol} {codes[symbol]:0{length}b}\n")
