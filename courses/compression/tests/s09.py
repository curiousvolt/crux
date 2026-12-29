"""Stage 9: raw DEFLATE with dynamic Huffman blocks only, judged by zlib.

The decision is where one block ends and the next one starts. Two costs pull against each other: the size of the
stream, and the tokens that must be kept until their block is over. The steps are limited as well, so that the cuts
cannot be found by trying them all. The floor of the size holds for every program: the files are random bytes of 32
values, so each byte carries 5 bits that nothing can predict.
"""
import heapq
import random
import re
import struct
import sys
import zlib
from collections import Counter
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import kit  # noqa: E402
from crux_test import Fail  # noqa: E402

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

# ---------------------------------------------------------------- the tester's own DEFLATE reader and writer
LBASE = [3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258]
LEXT = [0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0]
DBASE = [1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537, 2049, 3073,
         4097, 6145, 8193, 12289, 16385, 24577]
DEXT = [0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13]
CL_ORDER = [16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15]


def make_table(lengths):
    """Lookup table for a canonical code: returns (table, bits). Entry = symbol * 16 + length, 0 = no code."""
    ml = max(lengths) if lengths and max(lengths) else 1
    count = [0] * 17
    for l in lengths:
        count[l] += 1
    count[0] = 0
    left = 1
    for l in range(1, 16):
        left = (left << 1) - count[l]
        if left < 0:
            raise ValueError("the code lengths are over-subscribed")
    nxt = [0] * 17
    code = 0
    for l in range(1, 16):
        code = (code + count[l - 1]) << 1
        nxt[l] = code
    table = [0] * (1 << ml)
    for sym, l in enumerate(lengths):
        if l:
            c = nxt[l]
            nxt[l] += 1
            rev = int(format(c, "0%db" % l)[::-1], 2)
            for j in range(1 << (ml - l)):
                table[rev | (j << l)] = sym * 16 + l
    return table, ml


FIXED_LIT_LENS = [8] * 144 + [9] * 112 + [7] * 24 + [8] * 8
FIXED_TABLES = (make_table(FIXED_LIT_LENS), make_table([5] * 32))


class _Bits:
    def __init__(self, data):
        self.d = data
        self.i = 0
        self.buf = 0
        self.n = 0

    def get(self, k):
        while self.n < k:
            if self.i >= len(self.d):
                raise ValueError("the data ends too early")
            self.buf |= self.d[self.i] << self.n
            self.i += 1
            self.n += 8
        v = self.buf & ((1 << k) - 1)
        self.buf >>= k
        self.n -= k
        return v

    def align(self):
        drop = self.n % 8
        self.buf >>= drop
        self.n -= drop

    def sym(self, tb):
        table, ml = tb
        while self.n < ml and self.i < len(self.d):
            self.buf |= self.d[self.i] << self.n
            self.i += 1
            self.n += 8
        e = table[self.buf & ((1 << ml) - 1)]
        if not e:
            raise ValueError("invalid code")
        l = e & 15
        if l > self.n:
            raise ValueError("the data ends too early")
        self.buf >>= l
        self.n -= l
        return e >> 4


def scan_deflate(data):
    """Independent reader. Returns (output, list of block types, unused trailing bytes, list of tokens in each block).
    Raises ValueError."""
    r = _Bits(data)
    out = bytearray()
    types = []
    sizes = []
    while True:
        final = r.get(1)
        t = r.get(2)
        if t == 3:
            raise ValueError("block type 3 is reserved")
        types.append(t)
        if t == 0:
            r.align()
            ln = r.get(16)
            nl = r.get(16)
            if ln != (~nl & 0xFFFF):
                raise ValueError("stored block length check failed")
            for _ in range(ln):
                out.append(r.get(8))
        else:
            if t == 1:
                lt, dt = FIXED_TABLES
            else:
                hlit = r.get(5) + 257
                hdist = r.get(5) + 1
                hclen = r.get(4) + 4
                cl = [0] * 19
                for i in range(hclen):
                    cl[CL_ORDER[i]] = r.get(3)
                ct = make_table(cl)
                lens = []
                while len(lens) < hlit + hdist:
                    s = r.sym(ct)
                    if s < 16:
                        lens.append(s)
                    elif s == 16:
                        if not lens:
                            raise ValueError("repeat with nothing before it")
                        lens += [lens[-1]] * (3 + r.get(2))
                    elif s == 17:
                        lens += [0] * (3 + r.get(3))
                    else:
                        lens += [0] * (11 + r.get(7))
                if len(lens) > hlit + hdist or lens[256] == 0:
                    raise ValueError("bad code length table")
                lt = make_table(lens[:hlit])
                dt = make_table(lens[hlit:])
            tokens = 0
            while True:
                s = r.sym(lt)
                tokens += s != 256
                if s < 256:
                    out.append(s)
                elif s == 256:
                    sizes.append(tokens)
                    break
                else:
                    if s > 285:
                        raise ValueError("invalid length code")
                    i = s - 257
                    length = LBASE[i] + r.get(LEXT[i])
                    ds = r.sym(dt)
                    if ds > 29:
                        raise ValueError("invalid distance code")
                    d = DBASE[ds] + r.get(DEXT[ds])
                    if d > len(out):
                        raise ValueError("distance too far back")
                    for _ in range(length):
                        out.append(out[-d])
        if final:
            break
    return bytes(out), types, len(data) - (r.i - r.n // 8), sizes


class BitOut:
    """The tester's bit writer, used to hand-build streams."""

    def __init__(self):
        self.out = bytearray()
        self.acc = 0
        self.n = 0

    def put(self, value, count):
        self.acc |= value << self.n
        self.n += count
        while self.n >= 8:
            self.out.append(self.acc & 255)
            self.acc >>= 8
            self.n -= 8

    def code(self, code, length):
        self.put(int(format(code, "0%db" % length)[::-1], 2), length)

    def align(self):
        if self.n:
            self.put(0, 8 - self.n)

    def done(self):
        self.align()
        return bytes(self.out)


def fixed_symbol(bo, sym):
    if sym < 144:
        bo.code(0x30 + sym, 8)
    elif sym < 256:
        bo.code(0x190 + sym - 144, 9)
    elif sym < 280:
        bo.code(sym - 256, 7)
    else:
        bo.code(0xC0 + sym - 280, 8)


def fixed_block(bo, tokens, final=True):
    """tokens: ints (literals) or (length, distance) pairs. Written with the fixed code."""
    bo.put(1 if final else 0, 1)
    bo.put(1, 2)
    for t in tokens:
        if isinstance(t, int):
            fixed_symbol(bo, t)
        else:
            length, dist = t
            i = max(k for k in range(29) if LBASE[k] <= length)
            fixed_symbol(bo, 257 + i)
            bo.put(length - LBASE[i], LEXT[i])
            j = max(k for k in range(30) if DBASE[k] <= dist)
            bo.code(j, 5)
            bo.put(dist - DBASE[j], DEXT[j])
    fixed_symbol(bo, 256)


def stored_block(bo, data, final=True):
    bo.put(1 if final else 0, 1)
    bo.put(0, 2)
    bo.align()
    bo.out += struct.pack("<HH", len(data), len(data) ^ 0xFFFF) + data


def check(ctx, label, data):
    path = ctx.write(f"input{len(list(ctx.tmp.iterdir()))}.bin", data)
    out = fresh(ctx, "dynamic")
    ran = f"deflate {path.name} {out.name}"
    ctx.run("deflate", path, out, about=label)
    blob = ctx.read(out, ran)
    what = label + (f" (file: {shown(data, 24)})" if len(data) <= 24 else "")
    judge_deflate(blob, data, ran, what)
    try:
        _, types, _, _ = scan_deflate(blob)
    except ValueError as error:
        raise Fail(f"The stream `{ran}` wrote for {label} could not be read: {error}.") from None
    if set(types) != {2}:
        names = {0: "stored (00)", 1: "fixed (01)", 2: "dynamic (10)", 3: "invalid (11)"}
        raise Fail(f"Stage 9 must use only dynamic Huffman blocks (BTYPE 10), even for an empty file, but the stream for "
                   f"{label} has blocks of type {', '.join(names[t] for t in sorted(set(types)))}.",
                   "every block has BTYPE 10", f"block types: {types[:10]}")
    base = len(raw_deflate(data, 9))
    if len(blob) > 2 * base + 64:
        raise Fail(f"Your output for {label} is {len(blob)} bytes, but zlib needs only {base}. "
                   f"Are repeats replaced by matches and are the codes fitted to this file?",
                   f"at most {2 * base + 64} bytes", f"{len(blob)} bytes")


SIZE_LIMIT = 0.75    # decision: the stream may take this share of the file (see the lesson)
TOKEN_LIMIT = 16384  # decision: tokens in the largest block, all of which must be kept until it is over
STEPS_LIMIT = 80     # decision: steps of the whole compressor for each byte


def block_costs(ctx, label, name, data):
    path = ctx.write(name, data)
    out = fresh(ctx, "blocks")
    ran = f"deflate {path.name} {out.name}"
    res = kit.counted(ctx, "steps", "deflate", path, out, about=label)
    blob = ctx.read(out, ran)
    judge_deflate(blob, data, ran, label)
    floor = len(data) * 5 // 8
    ctx.measure(f"size ({label})", max(len(blob), floor), "bytes", floor, round(SIZE_LIMIT * len(data)),
                think="Work out how many bytes of this stream are headers. Then ask which values each block holds, and "
                      "what a code costs when it must also cover values that never appear near it.")
    ctx.measure(f"tokens in the largest block ({label})", max(scan_deflate(blob)[3]), "tokens", limit=TOKEN_LIMIT,
                think="No bit of a block can be written before its last token is known. What ends a block in your "
                      "program when the data never changes?")
    ctx.measure(f"steps for each byte ({label})", res.steps / len(data), "steps", limit=STEPS_LIMIT,
                think="How often does your program build codes, and for how many blocks that it never writes?")


def run(ctx):
    rng = ctx.rng
    check(ctx, "a single letter", b"a")
    check(ctx, "an empty file (a dynamic block with only the end-of-block code)", b"")
    check(ctx, "a short text with one repeat", b"abcabcabc")
    check(ctx, "ten equal bytes", b"a" * 10)
    check(ctx, "one random byte", bytes([rng.randrange(256)]))
    check(ctx, "every byte value once", bytes(range(256)))
    check(ctx, "text", gen_text(rng, rng.randrange(3000, 20000)))
    check(ctx, "random bytes", gen_random(rng, rng.randrange(2000, 6000)))
    check(ctx, "1000 equal bytes", bytes([rng.randrange(256)]) * 1000)
    check(ctx, "two bytes only, mixed", bytes(rng.choices([7, 200], k=3000)))
    check(ctx, "text, runs and copies", gen_mixed(rng, 30000))
    check(ctx, "a copy exactly 32768 bytes back", gen_far(rng, 32768))
    block = gen_random(rng, 258)
    check(ctx, "a 258 byte block repeated", block * 3)
    check(ctx, "a very skewed file (many rare bytes)", gen_fib(rng, 21))
    check(ctx, "skewed random bytes with rare symbols", gen_skewed(rng, 60000, 30, 0.45))
    check(ctx, "a skewed file with many different byte values", bytes(rng.choices(range(256), [0.9 ** i for i in range(256)], k=40000)))
    check(ctx, "100000 equal bytes", bytes([rng.randrange(256)]) * 100000)
    check(ctx, "text of about 100 KB", gen_text(rng, 100000))
    parts = [rng.randrange(4000, 8000) for _ in range(10)]
    block_costs(ctx, "10 unlike parts", "unlike.bin", kit.letters(rng, parts))
    block_costs(ctx, "all alike", "alike.bin", kit.letters(rng, [100000]))
