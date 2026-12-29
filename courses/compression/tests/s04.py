"""Stage 4: canonical codes from lengths (RFC 1951 section 3.2.2).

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


def canon(lengths):
    maxl = max(lengths.values(), default=0)
    count = [0] * (maxl + 2)
    for l in lengths.values():
        if l:
            count[l] += 1
    nxt = [0] * (maxl + 2)
    code = 0
    for bits in range(1, maxl + 1):
        code = (code + count[bits - 1]) << 1
        nxt[bits] = code
    out = {}
    for s in sorted(lengths):
        l = lengths[s]
        if l:
            out[s] = format(nxt[l], "0%db" % l)
            nxt[l] += 1
    return out


def random_complete(rng, n, maxdepth=15):
    depths = [0]
    while len(depths) < n:
        i = rng.randrange(len(depths))
        if depths[i] < maxdepth:
            d = depths.pop(i) + 1
            depths += [d, d]
    return depths


def check(ctx, label, lengths, note=""):
    text = "".join(f"{s} {l}\n" for s, l in sorted(lengths.items()))
    path = ctx.write(f"lengths{len(list(ctx.tmp.iterdir()))}.txt", text.encode())
    ran = f"codes {path.name}"
    res = ctx.run("codes", path, about=label)
    lines, _ = parse_lines(res, ran, r"\d+ [01]+", "symbol code")
    code_of = dict(line.split(" ") for line in lines)
    codes = list(code_of.values())
    for a in codes:
        for b in codes:
            if a != b and b.startswith(a):
                raise Fail(f"`{ran}` gave codes that are not prefix-free ({label}): `{a}` is the start of `{b}`. "
                           f"A decoder could not tell where `{a}` ends.", "no code is the start of another code",
                           f"`{a}` and `{b}`")
    # Decode round trip: write random symbols with your codes, then read them back with the same table.
    table = {c: s for s, c in code_of.items()}
    message = [ctx.rng.choice(list(code_of)) for _ in range(300)]
    bits = "".join(code_of[s] for s in message)
    decoded, current = [], ""
    for bit in bits:
        current += bit
        if current in table:
            decoded.append(table[current])
            current = ""
    if decoded != message:
        raise Fail(f"`{ran}` gave codes ({label}) that do not read back: a message of {len(message)} symbols "
                   f"came back different. Check that the codes are prefix-free.", "the same symbols", "different symbols")
    want = [f"{s} {c}" for s, c in canon(lengths).items()]
    if lines != want:
        shown_in = "Input lines `symbol length`: " + ", ".join(f"{s}:{l}" for s, l in sorted(lengths.items())[:12])
        try:
            same_lines(lines, want, ran, label)
        except Fail as f:
            f.message += f" {note} {shown_in}"
            raise


def run(ctx):
    rng = ctx.rng
    rfc = {0: 3, 1: 3, 2: 3, 3: 3, 4: 3, 5: 2, 6: 4, 7: 4}
    check(ctx, "the example from RFC 1951 (symbols 0-7)", rfc,
          "Codes are handed out shortest first; inside one length by increasing symbol, "
          "and each time the length grows the code is shifted left.")
    check(ctx, "one symbol", {65: 1})
    check(ctx, "two symbols", {3: 1, 200: 1})
    check(ctx, "lengths 1, 2, 3, 3", {10: 1, 11: 2, 12: 3, 13: 3})
    check(ctx, "symbols with a gap and unused (length 0) symbols", {0: 0, 1: 2, 2: 0, 3: 2, 4: 2, 5: 0, 6: 3, 7: 3})
    fixed = dict(enumerate([8] * 144 + [9] * 112 + [7] * 24 + [8] * 8))
    check(ctx, "the fixed DEFLATE literal/length code (286 symbols)", {s: l for s, l in fixed.items() if s < 286})
    for _ in range(6):
        n = rng.randrange(3, 287)
        depths = random_complete(rng, n)
        syms = sorted(rng.sample(range(286), n))
        rng.shuffle(depths)
        lengths = dict(zip(syms, depths))
        pool = [x for x in range(286) if x not in lengths]
        for s in rng.sample(pool, min(3, len(pool))):
            lengths[s] = 0
        check(ctx, f"a random complete code with {n} symbols", lengths)
    chain = {i: min(i + 1, 15) for i in range(16)}
    chain[15] = 15
    check(ctx, "a deep code with lengths 1 to 15", chain)
