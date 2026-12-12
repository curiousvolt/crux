"""Stage 8: Huffman code lengths with a maximum, using package-merge.

Package-merge is optimal for any maximum and always gives a complete code.
"""
import sys

from codes import read_pairs


def limit_lengths(counts, max_length):
    """counts: {symbol: count}. Returns {symbol: length}, none above max_length."""
    if len(counts) > 2 ** max_length:
        raise ValueError("too many symbols for this maximum length")
    if len(counts) == 1:
        return {symbol: 1 for symbol in counts}

    # Each item is (weight, symbols it stands for). A symbol's code length is
    # how many chosen items contain it.
    leaves = sorted(((count, (symbol,)) for symbol, count in counts.items()),
                    key=lambda item: item[0])
    row = leaves
    for _ in range(max_length - 1):
        # Pair up neighbours into "packages", then merge them with the leaves.
        packages = [(row[i][0] + row[i + 1][0], row[i][1] + row[i + 1][1])
                    for i in range(0, len(row) - 1, 2)]
        row = sorted(leaves + packages, key=lambda item: item[0])

    lengths = {symbol: 0 for symbol in counts}
    for _, symbols in row[:2 * len(counts) - 2]:
        for symbol in symbols:
            lengths[symbol] += 1
    return lengths


def run_limit(args):
    max_length = int(args[0])
    counts = dict(read_pairs(args[1]))
    lengths = limit_lengths(counts, max_length)
    for symbol in sorted(lengths):
        sys.stdout.write(f"{symbol} {lengths[symbol]}\n")
