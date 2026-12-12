"""Stage 3: bits. `pack` and `unpack`, first bit in the lowest bit of the byte.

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


def pack_ref(text):
    out = bytearray()
    for i in range(0, len(text), 8):
        out.append(int(text[i:i + 8][::-1], 2))
    return bytes(out)


def bin8(data):
    return " ".join(format(b, "08b") for b in data[:12]) + (" ..." if len(data) > 12 else "") if data else "(empty file)"


def check_pack(ctx, label, text):
    src = ctx.write(f"bits{len(list(ctx.tmp.iterdir()))}.txt", text.encode())
    out = fresh(ctx, "packed")
    ran = f"pack {src.name} {out.name}"
    ctx.run("pack", src, out, about=label)
    got = ctx.read(out, ran)
    want = pack_ref(text)
    if got != want:
        shown_bits = text if len(text) <= 40 else text[:40] + "..."
        raise Fail(f"`{ran}` wrote the wrong bytes for {label} (bits '{shown_bits}'). "
                   f"The FIRST bit goes into the LOWEST bit of the first byte, unused high bits are 0, "
                   f"and a last partial byte must still be written.",
                   f"{len(want)} bytes: {bin8(want)}", f"{len(got)} bytes: {bin8(got)}")
    return want


def check_unpack(ctx, label, data, n, text):
    src = ctx.write(f"packed{len(list(ctx.tmp.iterdir()))}.bin", data)
    out = fresh(ctx, "unpacked", ".txt")
    ran = f"unpack {src.name} {out.name} {n}"
    ctx.run("unpack", src, out, n, about=label)
    got = ctx.read(out, ran).rstrip(b"\r\n")
    if got != text.encode():
        raise Fail(f"`{ran}` wrote the wrong text for {label}. The file holds {len(data)} bytes ({bin8(data)}); "
                   f"you must write exactly the first {n} bits, lowest bit of each byte first, as the characters 0 and 1.",
                   (text if len(text) <= 80 else text[:80] + "...") + f" ({len(text)} characters)",
                   (got.decode("ascii", "replace")[:80]) + f" ({len(got)} characters)")


def run(ctx):
    rng = ctx.rng
    pack_cases = [
        ("a single 1 bit", "1"),
        ("a single 0 bit", "0"),
        ("eight bits, first one set", "10000000"),
        ("eight bits, last one set", "00000001"),
        ("three bits", "101"),
        ("a full byte of ones", "11111111"),
        ("nine ones (needs a partial second byte)", "111111111"),
        ("no bits at all (the output file must still be written)", ""),
        ("a multiple of 8 bits", "".join(rng.choice("01") for _ in range(8 * rng.randrange(2, 20)))),
        ("random bits", "".join(rng.choice("01") for _ in range(rng.randrange(1, 200)))),
        ("random bits, 7 more than a multiple of 8", "".join(rng.choice("01") for _ in range(8 * rng.randrange(1, 9) + 7))),
        ("100000 random bits", "".join(rng.choice("01") for _ in range(100000))),
        ("a long run of ones", "1" * 1001),
    ]
    packed = []
    for label, text in pack_cases:
        packed.append((label, text, check_pack(ctx, label, text)))
    unpack_cases = [
        ("one byte, 1 bit", b"\x01", 1, "1"),
        ("one byte, all 8 bits", b"\x01", 8, "10000000"),
        ("one byte 0x80, 8 bits", b"\x80", 8, "00000001"),
        ("two bytes, 9 bits", b"\xff\x01", 9, "111111111"),
        ("zero bits (write an empty file)", b"\xff", 0, ""),
    ]
    for label, text, data in packed:
        n = len(text)
        unpack_cases.append((f"the packed form of '{text[:20]}'", data, n, text))
        if n > 3:
            k = rng.randrange(1, n)
            unpack_cases.append((f"only the first {k} bits of a longer file", data, k, text[:k]))
    for label, data, n, text in unpack_cases:
        check_unpack(ctx, label, data, n, text)
