"""Stage 2: lengths. Any optimal Huffman code length assignment is accepted.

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


def check(ctx, label, data, show_input=False):
    path = ctx.write(f"input{len(list(ctx.tmp.iterdir()))}.bin", data)
    ran = f"lengths {path.name}"
    res = ctx.run("lengths", path, about=label)
    counts = Counter(data)
    syms = sorted(counts)
    lines, groups = parse_lines(res, ran, r"(\d+) (\d+)", "byte length")
    pairs = [(int(a), int(b)) for a, b in groups]
    inp = f" The file holds {shown(data)}." if len(data) <= 30 else ""
    if not data:
        if pairs:
            raise Fail(f"`{ran}` printed lines for an empty file.", "no output", cut_lines(lines))
        return
    got_syms = [p[0] for p in pairs]
    if sorted(got_syms) == syms and got_syms != syms:
        raise Fail(f"`{ran}` must print the bytes in increasing order for {label}.{inp}", cut_lines(
            f"{s} ?" for s in syms), cut_lines(lines))
    if got_syms != syms:
        raise Fail(f"`{ran}` should print one line for each byte value that appears in the file ({label}); "
                   f"you printed {len(got_syms)} lines, expected {len(syms)}.{inp}",
                   "bytes: " + " ".join(map(str, syms[:30])), "bytes: " + " ".join(map(str, got_syms[:30])))
    best = huffman_cost(list(counts.values()))
    ref = huffman_lengths_ref(counts)
    want = cut_lines(f"{s} {ref[s]}" for s in syms) + f"\n(one optimal answer, {best} bits in total; any answer with {best} bits is accepted)"
    if any(l < 1 for _, l in pairs):
        raise Fail(f"A code length must be at least 1 ({label}). One distinct byte gets length 1, never 0.{inp}",
                   want, cut_lines(lines))
    if len(syms) == 1:
        if pairs[0][1] != 1:
            raise Fail(f"A file with only one distinct byte must give that byte length 1.{inp}", want, cut_lines(lines))
        return
    k = kraft(l for _, l in pairs)
    if k != 1:
        raise Fail(f"The lengths for {label} do not make a complete prefix code: the sum of 2^-length is {k}, "
                   f"it should be exactly 1.{inp} This happens when the wrong nodes are merged.", want, cut_lines(lines))
    cost = sum(counts[s] * l for s, l in pairs)
    if cost != best:
        raise Fail(f"The lengths for {label} are valid but not the best: they cost {cost} bits in total "
                   f"(count x length added up), the best possible is {best}.{inp} "
                   f"Ask which groups each step of the Huffman method joins, and what that does to the total.",
                   f"lengths with a total cost of {best} bits", cut_lines(lines))


def run(ctx):
    rng = ctx.rng
    cases = [
        ("a tiny file", b"aaabbc"),
        ("a file with two different bytes", b"abababb"),
        ("an empty file", b""),
        ("one byte", bytes([rng.randrange(256)])),
        ("one byte value repeated", bytes([rng.randrange(256)]) * rng.randrange(2, 500)),
        ("four bytes with counts 1 2 4 8", b"a" + b"b" * 2 + b"c" * 4 + b"d" * 8),
        ("every byte value once", bytes(range(256))),
        ("English-like text", gen_text(rng, rng.randrange(3000, 9000))),
        ("random bytes", gen_random(rng, rng.randrange(1000, 4000))),
        ("a skewed file", gen_skewed(rng, 20000, rng.randrange(5, 60), 0.7)),
        ("counts that grow like Fibonacci numbers (a very deep tree)", gen_fib(rng, 22)),
        ("a skewed file of about 100 KB", gen_skewed(rng, 100000, 40, 0.85)),
    ]
    for _ in range(4):
        k = rng.randrange(3, 70)
        syms = rng.sample(range(256), k)
        data = b"".join(bytes([s]) * rng.randrange(1, 300) for s in syms)
        cases.append((f"{k} different bytes with random counts", data))
    for label, data in cases:
        check(ctx, label, data)
