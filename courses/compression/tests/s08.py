"""Stage 8: length-limited code lengths. Complete code, no length above MAX, optimal when plain Huffman fits.

This file is self-contained (it only needs crux_test and the standard library).
It is built from shared pieces; edit with care.
"""
import heapq
import random
import re
import struct
import zlib
from collections import Counter
from fractions import Fraction

from crux_test import Fail

# ---------------------------------------------------------------- helpers shared by the stage tests


def shown(data, limit=40):
    data = bytes(data)
    if len(data) <= limit:
        return repr(data)
    return repr(data[:limit]) + f"... ({len(data)} bytes in total)"


def cut_lines(lines, limit=14):
    lines = list(lines)
    text = "\n".join(lines[:limit])
    if len(lines) > limit:
        text += f"\n... ({len(lines)} lines in total)"
    return text if lines else "(nothing)"


def fresh(ctx, stem, ext=".bin"):
    """A path in the test folder that does not exist yet, so an old file is never mistaken for new output."""
    n = 0
    while True:
        path = ctx.tmp / f"{stem}{n}{ext}"
        if not path.exists():
            return path
        n += 1


def parse_lines(res, ran, pattern, form):
    """Check every output line against a pattern. Returns (lines, list of regex groups)."""
    lines = res.lines()
    groups = []
    for number, line in enumerate(lines, 1):
        m = re.fullmatch(pattern, line)
        if not m:
            raise Fail(f"`{ran}` printed a line that is not in the form `{form}` (line {number}: {line[:60]!r}).",
                       f"every line looks like: {form}", cut_lines(lines))
        groups.append(m.groups())
    return lines, groups


def same_lines(got, want, ran, what):
    if got == want:
        return
    first = next((i for i in range(min(len(got), len(want))) if got[i] != want[i]), None)
    if first is not None:
        detail = f"Line {first + 1} should be `{want[first]}` but is `{got[first]}`."
    elif len(got) < len(want):
        detail = f"Your output stops after {len(got)} lines but {len(want)} were expected."
    else:
        detail = f"Your output has {len(got)} lines but only {len(want)} were expected."
    raise Fail(f"`{ran}` gave the wrong output for {what}. {detail}", cut_lines(want), cut_lines(got))


def huffman_cost(weights):
    """Cheapest total number of bits for a prefix code (one symbol costs 1 bit each)."""
    weights = [w for w in weights if w > 0]
    if not weights:
        return 0
    if len(weights) == 1:
        return weights[0]
    heap = list(weights)
    heapq.heapify(heap)
    total = 0
    while len(heap) > 1:
        a = heapq.heappop(heap)
        b = heapq.heappop(heap)
        total += a + b
        heapq.heappush(heap, a + b)
    return total


def huffman_lengths_ref(counts):
    """One optimal answer, used only to show an example."""
    syms = sorted(counts)
    if len(syms) <= 1:
        return {s: 1 for s in syms}
    heap = [(counts[s], i, [s]) for i, s in enumerate(syms)]
    heapq.heapify(heap)
    length = {s: 0 for s in syms}
    nxt = len(syms)
    while len(heap) > 1:
        w1, _, a = heapq.heappop(heap)
        w2, _, b = heapq.heappop(heap)
        for s in a + b:
            length[s] += 1
        heapq.heappush(heap, (w1 + w2, nxt, a + b))
        nxt += 1
    return length


def kraft(lengths):
    return sum(Fraction(1, 2 ** l) for l in lengths)


WORDS = ["the", "quick", "brown", "fox", "jumps", "over", "lazy", "dog", "compress", "huffman", "bytes", "stream",
         "window", "match", "length", "distance", "block", "code", "table", "and", "of", "a"]


def gen_text(rng, n):
    parts = []
    size = 0
    while size < n:
        w = rng.choice(WORDS) + rng.choice([" ", " ", " ", ", ", ". ", "\n"])
        parts.append(w)
        size += len(w)
    return "".join(parts).encode()[:n]


def gen_random(rng, n):
    return rng.randbytes(n)


def gen_skewed(rng, n, k=20, ratio=0.6):
    symbols = rng.sample(range(256), k)
    weights = [ratio ** i for i in range(k)]
    return bytes(rng.choices(symbols, weights, k=n))


def gen_fib(rng, k=21):
    """Counts 1,1,2,3,5,8... shuffled: plain Huffman gives a code about k-1 bits long."""
    a, b = 1, 1
    data = []
    for sym in rng.sample(range(256), k):
        data += [sym] * a
        a, b = b, a + b
    rng.shuffle(data)
    return bytes(data)


def gen_far(rng, dist, size=200):
    """A random block that appears again exactly dist bytes later."""
    block = rng.randbytes(size)
    return block + rng.randbytes(dist - size) + block


def gen_mixed(rng, n):
    """Text, runs, random pieces and copies of earlier parts."""
    out = bytearray()
    while len(out) < n:
        kind = rng.randrange(4)
        if kind == 0:
            out += gen_text(rng, rng.randrange(20, 400))
        elif kind == 1:
            out += bytes([rng.randrange(256)]) * rng.randrange(3, 300)
        elif kind == 2:
            out += rng.randbytes(rng.randrange(5, 100))
        elif out:
            start = rng.randrange(len(out))
            out += out[start:start + rng.randrange(3, 500)]
    return bytes(out[:n])


def raw_deflate(data, level=9, strategy=zlib.Z_DEFAULT_STRATEGY, mem=8):
    c = zlib.compressobj(level, zlib.DEFLATED, -15, mem, strategy)
    return c.compress(data) + c.flush()


def judge_deflate(blob, data, ran, what):
    """Let zlib read a raw DEFLATE stream. Fails with a clear message unless it is complete and equals data."""
    d = zlib.decompressobj(-15)
    try:
        got = d.decompress(blob)
    except zlib.error as error:
        raise Fail(f"zlib could not read the file `{ran}` wrote for {what}: {error}. "
                   f"Check the bit order, the code table and the end-of-block code.",
                   "a valid raw DEFLATE stream", f"{len(blob)} bytes starting {shown(blob, 16)}") from None
    if not d.eof:
        raise Fail(f"The stream `{ran}` wrote for {what} stops before the last block is finished. "
                   f"Is the end-of-block code (256) written, and is the final-block bit set?",
                   "a complete stream", f"{len(blob)} bytes starting {shown(blob, 16)}")
    if d.unused_data:
        raise Fail(f"The file `{ran}` wrote for {what} has {len(d.unused_data)} extra bytes after the final block.",
                   "nothing after the final block", shown(d.unused_data, 16))
    if got != data:
        at = next((i for i in range(min(len(got), len(data))) if got[i] != data[i]), min(len(got), len(data)))
        raise Fail(f"zlib read your stream for {what} but got different bytes (first difference at byte {at}, "
                   f"{len(got)} bytes instead of {len(data)}).", shown(data[at:at + 20]), shown(got[at:at + 20]))
    return got


def package_cost(weights, limit):
    w = sorted(weights)
    n = len(w)
    if n == 1:
        return w[0]
    cur = w[:]
    for _ in range(limit - 1):
        cur = sorted(w + [cur[i] + cur[i + 1] for i in range(0, len(cur) - 1, 2)])
    return sum(cur[:2 * n - 2])


def tree_depths(counts, rng):
    """Longest code of a Huffman tree built with a random choice among equal weights."""
    heap = [(c, rng.random(), 0) for c in counts]
    heapq.heapify(heap)
    while len(heap) > 1:
        a = heapq.heappop(heap)
        b = heapq.heappop(heap)
        heapq.heappush(heap, (a[0] + b[0], rng.random(), max(a[2], b[2]) + 1))
    return heap[0][2]


def check(ctx, label, counts, limit):
    text = "".join(f"{s} {c}\n" for s, c in sorted(counts.items()))
    path = ctx.write(f"counts{len(list(ctx.tmp.iterdir()))}.txt", text.encode())
    ran = f"limit {limit} {path.name}"
    res = ctx.run("limit", limit, path, about=label)
    lines, groups = parse_lines(res, ran, r"(\d+) (\d+)", "symbol length")
    pairs = [(int(a), int(b)) for a, b in groups]
    syms = sorted(counts)
    info = f" Input: {', '.join(f'{s}:{counts[s]}' for s in syms[:10])}{' ...' if len(syms) > 10 else ''} and MAX = {limit}."
    if [p[0] for p in pairs] != syms:
        raise Fail(f"`{ran}` must print one `symbol length` line for every input symbol, in increasing order ({label}).{info}",
                   " ".join(map(str, syms[:30])), " ".join(str(p[0]) for p in pairs[:30]) or "(nothing)")
    if any(l < 1 or l > limit for _, l in pairs):
        bad = next(p for p in pairs if p[1] < 1 or p[1] > limit)
        raise Fail(f"A code length must be from 1 to {limit}, but symbol {bad[0]} got {bad[1]} ({label}).{info}",
                   f"every length from 1 to {limit}", cut_lines(lines))
    if len(syms) == 1:
        if pairs[0][1] != 1:
            raise Fail(f"One symbol must get length 1.{info}", "length 1", cut_lines(lines))
        return
    k = kraft(l for _, l in pairs)
    if k != 1:
        raise Fail(f"The lengths for {label} do not form a complete code: the sum of 2^-length is {k}, it must be exactly 1. "
                   f"A sum above 1 means the codes cannot all fit: if you shortened some codes, others must get longer to make room. A sum below 1 means some codes are longer than they need to be.{info}",
                   "sum of 2^-length = 1", f"sum = {k}\n" + cut_lines(lines))
    weights = list(counts.values())
    best = huffman_cost(weights)
    if package_cost(weights, limit) == best and all(tree_depths(weights, ctx.rng) <= limit for _ in range(25)):
        cost = sum(counts[s] * l for s, l in pairs)
        if cost != best:
            raise Fail(f"The plain Huffman code for {label} already fits in {limit} bits, so the answer must be optimal "
                       f"({best} bits in total) but yours costs {cost}.{info}", f"{best} bits in total", f"{cost} bits in total\n" + cut_lines(lines))


def run(ctx):
    rng = ctx.rng
    check(ctx, "five symbols that need a cap", {0: 1, 1: 2, 2: 4, 3: 8, 4: 16}, 3)
    check(ctx, "three symbols, no cap needed", {65: 5, 66: 2, 67: 1}, 15)
    check(ctx, "one symbol", {rng.randrange(256): rng.randrange(1, 100)}, 15)
    check(ctx, "two symbols and MAX 1", {3: 10, 9: 1}, 1)
    check(ctx, "four symbols, MAX 2", {0: 100, 1: 1, 2: 1, 3: 1}, 2)
    check(ctx, "eight equal counts, MAX 3", {i: 7 for i in range(8)}, 3)
    check(ctx, "three symbols, MAX 2", {0: 50, 1: 2, 2: 1}, 2)
    fib = [1, 1]
    while len(fib) < 20:
        fib.append(fib[-1] + fib[-2])
    for lim in (15, 10, 7, 5):
        check(ctx, f"20 symbols with Fibonacci counts, MAX {lim}", {i: c for i, c in enumerate(fib)}, lim)
    counts = {i: max(1, int(100000 * 0.62 ** i)) for i in range(40)}
    check(ctx, "40 symbols that fall off quickly, MAX 15", counts, 15)
    check(ctx, "all 256 equal, MAX 8", {i: 5 for i in range(256)}, 8)
    check(ctx, "19 symbols, MAX 7 (like the code length code)", {i: 2 ** (i % 12) + i for i in range(19)}, 7)
    for _ in range(6):
        n = rng.randrange(2, 287)
        low = max(1, (n - 1).bit_length())
        lim = rng.randrange(low, 16)
        counts = {s: rng.randrange(1, 5000) for s in rng.sample(range(286), n)}
        check(ctx, f"{n} random counts, MAX {lim}", counts, lim)
    n = 286
    counts = {i: max(1, int(60000 * 0.9 ** i)) + i % 3 for i in range(n)}
    check(ctx, "286 symbols with exponentially falling counts, MAX 15", counts, 15)
