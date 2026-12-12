"""Stage 2: Huffman code lengths (the length of each symbol's code)."""
import heapq
import sys

from frequencies import count_bytes


def huffman_lengths(counts):
    """counts: {symbol: count}, all counts above 0. Returns {symbol: length}.

    Repeatedly merge the two lightest groups. Every symbol inside a merged
    group ends up one level deeper in the tree, so its code gets one bit longer.
    """
    lengths = {symbol: 0 for symbol in counts}
    if len(counts) == 1:
        # A lone symbol still needs one bit, or the decoder could not tell
        # how many of them there are.
        for symbol in counts:
            lengths[symbol] = 1
        return lengths

    # The second field breaks ties so the heap never compares the lists.
    heap = [(count, i, [symbol]) for i, (symbol, count) in enumerate(counts.items())]
    heapq.heapify(heap)
    next_id = len(heap)
    while len(heap) > 1:
        count_a, _, group_a = heapq.heappop(heap)
        count_b, _, group_b = heapq.heappop(heap)
        for symbol in group_a + group_b:
            lengths[symbol] += 1
        heapq.heappush(heap, (count_a + count_b, next_id, group_a + group_b))
        next_id += 1
    return lengths


def run_lengths(args):
    data = open(args[0], "rb").read()
    counts = {b: c for b, c in enumerate(count_bytes(data)) if c > 0}
    lengths = huffman_lengths(counts)
    for symbol in sorted(lengths):
        sys.stdout.write(f"{symbol} {lengths[symbol]}\n")
