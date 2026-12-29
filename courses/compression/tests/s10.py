"""Stage 10: inflate stored, fixed, dynamic and multi-block streams; truncated or invalid data exits nonzero.

The decision is how to find the symbol that comes next. Two costs pull against each other: the steps for each byte, and
the memory that one open stream needs. The steps are measured on a short message, where the tables must be paid for,
and on a long file, where the search for each symbol counts. The memory is measured on a stream whose two codes are
as deep as DEFLATE allows.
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
    """Independent reader. Returns (output, list of block types, unused trailing bytes). Raises ValueError."""
    r = _Bits(data)
    out = bytearray()
    types = []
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
            while True:
                s = r.sym(lt)
                if s < 256:
                    out.append(s)
                elif s == 256:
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
    return bytes(out), types, len(data) - (r.i - r.n // 8)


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


def zlib_accepts(stream):
    d = zlib.decompressobj(-15)
    try:
        d.decompress(stream)
    except zlib.error:
        return False
    return d.eof


def good(ctx, label, stream, data):
    """The learner's inflate must give back data."""
    n = len(list(ctx.tmp.iterdir()))
    src = ctx.write(f"stream{n}.bin", stream)
    out = fresh(ctx, "plain")
    ran = f"inflate {src.name} {out.name}"
    ctx.run("inflate", src, out, about=label)
    got = ctx.read(out, ran)
    if got != data:
        at = next((i for i in range(min(len(got), len(data))) if got[i] != data[i]), min(len(got), len(data)))
        raise Fail(f"`{ran}` gave the wrong bytes for {label} (first difference at byte {at}; you wrote {len(got)} bytes, "
                   f"expected {len(data)}). The stream is {len(stream)} bytes: {shown(stream, 16)}.",
                   shown(data[at:at + 20]) + f" ({len(data)} bytes)", shown(got[at:at + 20]) + f" ({len(got)} bytes)")


def bad(ctx, label, stream):
    """The learner's inflate must exit with a nonzero code."""
    n = len(list(ctx.tmp.iterdir()))
    src = ctx.write(f"broken{n}.bin", stream)
    out = fresh(ctx, "plain")
    ran = f"inflate {src.name} {out.name}"
    res = ctx.run("inflate", src, out, check=False, about=label)
    if res.code == 0:
        raise Fail(f"`{ran}` finished with exit code 0, but the input is not a valid DEFLATE stream ({label}). "
                   f"Stop with an error (a nonzero exit code) when the data ends too early or breaks a rule. "
                   f"The input bytes are {shown(stream, 20)}.", "a nonzero exit code", "exit code 0")


def zsegments(parts):
    """parts: (data, level, strategy, mem). Each segment ends on a byte boundary, the last one has the final block."""
    blob = b""
    for k, (data, level, strategy, mem) in enumerate(parts):
        c = zlib.compressobj(level, zlib.DEFLATED, -15, mem, strategy)
        blob += c.compress(data)
        blob += c.flush(zlib.Z_FINISH if k == len(parts) - 1 else zlib.Z_SYNC_FLUSH)
    return blob


STEPS_LIMIT = 20               # decision: steps for each byte of output (see the lesson)
MEMORY_LIMIT = 128 * 1024      # decision: bytes that one open stream may hold
LADDER = list(range(1, 15)) + [15, 15]  # the lengths of a complete code of 16 symbols that is as deep as allowed


def canonical(lengths):
    """{symbol: (code, length)} by the rules of stage 4."""
    codes, code = {}, 0
    for length in range(1, 16):
        code <<= 1
        for symbol, n in enumerate(lengths):
            if n == length:
                codes[symbol] = (code, length)
                code += 1
    return codes


def deep_stream(rng, size):
    """One valid dynamic block in which both codes have the lengths 1, 2, 3, ... 14, 15, 15. Returns (stream, output)."""
    letters = rng.sample(range(97, 123), 12)
    symbols = letters[:6] + [257] + letters[6:9] + [265, 260] + letters[9:] + [256]
    distances = rng.sample(range(10), 10) + [11, 12, 13, 14, 15, 16]
    litlen_lengths, dist_lengths = [0] * 286, [0] * 30
    for symbol, length in zip(symbols, LADDER):
        litlen_lengths[symbol] = length
    for symbol, length in zip(distances, LADDER):
        dist_lengths[symbol] = length
    litlen, dist = canonical(litlen_lengths), canonical(dist_lengths)

    bo = BitOut()
    bo.put(1, 1)
    bo.put(2, 2)
    bo.put(29, 5)
    bo.put(29, 5)
    bo.put(15, 4)
    small_lengths = [4] * 16 + [0] * 3  # every code length is sent plainly, in 4 bits
    for symbol in CL_ORDER:
        bo.put(small_lengths[symbol], 3)
    small = canonical(small_lengths)
    for length in litlen_lengths + dist_lengths:
        bo.code(*small[length])

    out = bytearray()
    weights = [2.0 ** -n for n in LADDER]
    start = letters * 2 + [265] * 2 + symbols[:-1]  # every symbol at least once
    while start or len(out) < size:
        symbol = start.pop(0) if start else rng.choices(symbols[:-1], weights[:-1])[0]
        bo.code(*litlen[symbol])
        if symbol < 256:
            out.append(symbol)
            continue
        extra = rng.randrange(1 << LEXT[symbol - 257])
        bo.put(extra, LEXT[symbol - 257])
        length = LBASE[symbol - 257] + extra
        reach = [d for d in distances if DBASE[d] + (1 << DEXT[d]) <= len(out)]
        symbol = rng.choice(reach)
        extra = rng.randrange(1 << DEXT[symbol])
        bo.code(*dist[symbol])
        bo.put(extra, DEXT[symbol])
        for _ in range(length):
            out.append(out[-(DBASE[symbol] + extra)])
    bo.code(*litlen[256])
    stream = bo.done()
    if zlib.decompress(stream, -15) != out:
        raise RuntimeError("the tester made a bad stream")
    return stream, bytes(out)


def decode_costs(ctx):
    rng = ctx.rng

    def counted(count, label, name, stream, data):
        src = ctx.write(name, stream)
        out = fresh(ctx, "plain")
        res = kit.counted(ctx, count, "inflate", src, out, about=label)
        if ctx.read(out, f"inflate {src.name} {out.name}") != data:
            raise Fail(f"Your program gave the wrong bytes for {label}.")
        return res

    letters = rng.sample(range(32, 127), 90)
    message = kit.access_log(rng, 1000)
    long_file = bytes(rng.choices(letters, [0.97 ** i for i in range(90)], k=40000))
    for label, name, data, think in [
        ("a message of 1,000 bytes", "message.bin", message,
         "This stream is short, so most of the work comes before the first byte of output. What do you prepare, and how "
         "much of it is used?"),
        ("a file of 40,000 bytes", "file.bin", long_file,
         "Nearly all the work is finding the next symbol. How many lines run for one symbol, and how many of them for "
         "each bit?"),
    ]:
        res = counted("steps", label, name, raw_deflate(data), data)
        ctx.measure(f"steps for each byte ({label})", res.steps / len(data), "steps", limit=STEPS_LIMIT, think=think)
    stream, data = deep_stream(rng, 2000)
    res = counted("memory", "a stream with the deepest codes", "deep.bin", stream, data)
    ctx.measure("memory for a stream with the deepest codes", res.memory, "bytes", len(data), MEMORY_LIMIT,
                think="Only 16 symbols are in use in each code. What decides the size of your tables?")


def run(ctx):
    rng = ctx.rng
    D, F, H, R = zlib.Z_DEFAULT_STRATEGY, zlib.Z_FIXED, zlib.Z_HUFFMAN_ONLY, zlib.Z_RLE
    # 1. tiny hand-made streams, easy to follow
    good(ctx, "one stored block holding 'Hello'", b"\x01\x05\x00\xfa\xffHello", b"Hello")
    good(ctx, "an empty fixed block (only the end-of-block code)", b"\x03\x00", b"")
    bo = BitOut()
    fixed_block(bo, [ord("a"), ord("b"), (3, 2), ord("c")])
    good(ctx, "a fixed block with the text 'ab', then a copy of 3 bytes from 2 back (overlap), then 'c'", bo.done(), b"ababac")
    bo = BitOut()
    fixed_block(bo, [ord("x"), (258, 1)])
    good(ctx, "a fixed block with 'x' and a copy of 258 bytes from distance 1", bo.done(), b"x" * 259)
    bo = BitOut()
    stored_block(bo, b"abc", final=False)
    stored_block(bo, b"", final=False)
    fixed_block(bo, [ord("d")], final=False)
    stored_block(bo, b"ef")
    good(ctx, "four blocks in a row: stored, empty stored, fixed, stored", bo.done(), b"abcdef")
    raw = rng.randbytes(32768)
    bo = BitOut()
    fixed_block(bo, list(raw) + [(258, 32768), (3, 32768)])
    good(ctx, "a fixed block that copies from exactly 32768 bytes back", bo.done(), raw + raw[:258] + (raw + raw)[258:261])
    # 2. zlib made streams: stored, fixed, dynamic, several blocks
    text = gen_text(rng, rng.randrange(8000, 30000))
    samples = [
        ("an empty file, level 0", b"", 0, D, 8), ("an empty file, level 6", b"", 6, D, 8),
        ("one byte, stored", bytes([rng.randrange(256)]), 0, D, 8), ("one byte", bytes([rng.randrange(256)]), 6, D, 8),
        ("every byte value, stored", bytes(range(256)), 0, D, 8), ("every byte value", bytes(range(256)), 9, D, 8),
        ("text, stored blocks", text, 0, D, 8), ("random bytes (stored by zlib)", gen_random(rng, 5000), 6, D, 8),
        ("text, fixed Huffman only", text, 9, F, 8), ("a long run, fixed Huffman only", b"a" * 5000, 9, F, 8),
        ("text, dynamic Huffman", text, 9, D, 8), ("text, dynamic Huffman, fast level", text, 1, D, 8),
        ("1000 equal bytes (overlapping copies)", bytes([rng.randrange(256)]) * 1000, 6, D, 8),
        ("text, Huffman codes only (no matches)", text, 6, H, 8), ("runs, distance 1 matches only", gen_mixed(rng, 9000), 6, R, 8),
        ("skewed bytes, dynamic", gen_skewed(rng, 30000, 25, 0.6), 9, D, 8),
        ("a skewed file with a very deep code", gen_fib(rng, 21), 9, D, 8),
        ("text with many small blocks", gen_text(rng, 40000), 6, D, 1),
        ("mixed data with many small blocks", gen_mixed(rng, 40000), 9, D, 1),
        ("a copy 32768 bytes back", gen_far(rng, 32768), 9, D, 8), ("a copy 30000 bytes back", gen_far(rng, 30000), 9, D, 8),
        ("100 KB of text", gen_text(rng, 100000), 9, D, 8), ("100 KB stored (two stored blocks)", gen_random(rng, 100000), 0, D, 8),
    ]
    streams = []
    for label, data, level, strategy, mem in samples:
        s = raw_deflate(data, level, strategy, mem)
        streams.append((label, s, data))
        good(ctx, label, s, data)
    d1, d2, d3 = gen_text(rng, 3000), gen_random(rng, 2000), gen_mixed(rng, 6000)
    s = zsegments([(d1, 0, D, 8), (d2, 9, F, 8), (d3, 9, D, 8)])
    streams.append(("stored + fixed + dynamic blocks in one stream", s, d1 + d2 + d3))
    good(ctx, "a stream with a stored block, then a fixed block, then a dynamic block", s, d1 + d2 + d3)
    c = zlib.compressobj(9, zlib.DEFLATED, -15)
    chunks = [gen_text(rng, 4000) for _ in range(3)]
    s = b"".join(c.compress(x) + c.flush(zlib.Z_FULL_FLUSH) for x in chunks[:2]) + c.compress(chunks[2]) + c.flush()
    good(ctx, "several dynamic blocks separated by empty stored blocks", s, b"".join(chunks))
    c = zlib.compressobj(9, zlib.DEFLATED, -15)
    shared = gen_text(rng, 3000)
    s = c.compress(shared) + c.flush(zlib.Z_SYNC_FLUSH) + c.compress(shared) + c.flush()
    good(ctx, "a second block that copies from the first block", s, shared * 2)
    # 3. truncated and invalid data: a nonzero exit code is required
    bad(ctx, "an empty file, there is not even one block", b"")
    bad(ctx, "a stored block cut short", b"\x01\x05\x00\xfa\xffHel")
    bad(ctx, "a stored block whose length check (NLEN) is wrong", b"\x01\x05\x00\x00\x00Hello")
    bad(ctx, "the reserved block type 11", b"\x07\x00")
    bo = BitOut()
    fixed_block(bo, [(3, 1)])
    bad(ctx, "a copy that reaches back before the start of the output", bo.done())
    bo = BitOut()
    fixed_block(bo, [ord("a"), ord("b"), (3, 3)])
    bad(ctx, "a copy that reaches back 3 bytes when only 2 exist", bo.done())
    bo = BitOut()
    bo.put(1, 1)
    bo.put(1, 2)
    fixed_symbol(bo, 97)
    fixed_symbol(bo, 286)
    bad(ctx, "the unused length code 286", bo.done())
    bo = BitOut()
    bo.put(1, 1)
    bo.put(1, 2)
    fixed_symbol(bo, 97)
    fixed_symbol(bo, 257)
    bo.code(30, 5)
    bad(ctx, "the unused distance code 30", bo.done())
    ok = [("a stored stream", raw_deflate(text, 0)), ("a fixed Huffman stream", raw_deflate(text, 9, F)),
          ("a dynamic stream", raw_deflate(text, 9)), ("a stream with several blocks", streams[-1][1])]
    ok.append(("a small stream with many blocks", raw_deflate(gen_text(rng, 40000), 6, D, 1)))
    for label, s in ok:
        for k in (1, 2, rng.randrange(3, max(4, len(s) - 1))):
            cut = s[:max(0, len(s) - k)] if k < 3 else s[:k] if k < len(s) else s[:-1]
            if len(cut) < len(s) and not zlib_accepts(cut):
                bad(ctx, f"{label}, cut to {len(cut)} of {len(s)} bytes", cut)
    decode_costs(ctx)
