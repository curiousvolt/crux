"""Stage 11: gzip and gunzip (optional header fields, CRC32 and size checks).

This file is self-contained (it only needs crux_test and the standard library).
It is built from shared pieces; edit with care.
"""
import gzip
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
FIXED_TABLES = (make_table(FIXED_LIT_LENS), make_table([5] * 30))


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


def hexs(b):
    return " ".join(f"{x:02x}" for x in b)


def parse_member(blob, ran):
    """Split a one-member gzip file. Returns (flags, deflate bytes start, trailer start)."""
    if len(blob) < 18:
        raise Fail(f"The file `{ran}` wrote is only {len(blob)} bytes, too short for a gzip file (10 byte header + data + 8 byte trailer).")
    if blob[0] != 0x1F or blob[1] != 0x8B:
        raise Fail(f"A gzip file must start with the bytes 1f 8b, but yours starts with {hexs(blob[:2])}.", "1f 8b", hexs(blob[:2]))
    if blob[2] != 8:
        raise Fail(f"The compression method byte (third byte) must be 8 for DEFLATE, but it is {blob[2]}.", "08", f"{blob[2]:02x}")
    flg = blob[3]
    if flg & 0xE0:
        raise Fail(f"The flag byte {flg:#04x} sets reserved bits.")
    pos = 10
    try:
        if flg & 4:
            pos += 2 + (blob[pos] | blob[pos + 1] << 8)
        for bit in (8, 16):
            if flg & bit:
                pos = blob.index(b"\0", pos) + 1
        if flg & 2:
            pos += 2
    except (IndexError, ValueError):
        raise Fail("The optional header fields you set are not terminated properly.") from None
    return flg, pos


def check_gzip(ctx, label, data):
    path = ctx.write(f"input{len(list(ctx.tmp.iterdir()))}.bin", data)
    out = fresh(ctx, "packed", ".gz")
    ran = f"gzip {path.name} {out.name}"
    ctx.run("gzip", path, out, about=label)
    blob = ctx.read(out, ran)
    flg, start = parse_member(blob, ran)
    d = zlib.decompressobj(-15)
    try:
        got = d.decompress(blob[start:])
    except zlib.error as error:
        raise Fail(f"zlib could not read the DEFLATE data inside the file `{ran}` wrote for {label}: {error}. "
                   f"Is the header exactly where the data starts?", "valid DEFLATE data after the header", f"{len(blob)} bytes") from None
    if not d.eof:
        raise Fail(f"The DEFLATE data in the file for {label} does not end properly (missing end-of-block code or final block?).")
    if got != data:
        raise Fail(f"The DEFLATE data in the file for {label} decodes to different bytes ({len(got)} bytes, expected {len(data)}).",
                   shown(data, 24), shown(got, 24))
    trailer = d.unused_data
    crc = zlib.crc32(data)
    size = len(data) & 0xFFFFFFFF
    want = struct.pack("<II", crc, size)
    if len(trailer) != 8:
        raise Fail(f"After the DEFLATE data the file must end with 8 bytes (CRC32 and size) but there are {len(trailer)} bytes for {label}.",
                   "8 trailer bytes: " + hexs(want), "trailer bytes: " + hexs(trailer))
    if trailer != want:
        if trailer[:4] == struct.pack(">I", crc):
            note = "The CRC32 has its bytes in the wrong order: gzip stores it with the LEAST significant byte first."
        elif trailer[:4] == want[:4]:
            note = f"The CRC32 is right but the size is wrong: it must be the file size ({len(data)}) in 4 bytes, least significant byte first."
        else:
            note = f"The CRC32 of the original data is {crc:#010x}, stored as 4 bytes, least significant byte first."
        raise Fail(f"The 8 trailer bytes for {label} are wrong. {note}", "CRC32 + size: " + hexs(want), "you wrote: " + hexs(trailer))
    try:
        if gzip.decompress(blob) != data:
            raise Fail(f"Python's gzip module reads your file for {label} differently from the original.")
    except Fail:
        raise
    except Exception as error:
        raise Fail(f"Python's gzip module cannot read the file `{ran}` wrote for {label}: {error}") from None
    return blob


def make_member(data, flg=0, extra=b"", name=b"", comment=b"", level=9, mtime=0, size=None, crc=None):
    head = bytes([0x1F, 0x8B, 8, flg]) + struct.pack("<I", mtime) + b"\x00\x03"
    if flg & 4:
        head += struct.pack("<H", len(extra)) + extra
    if flg & 8:
        head += name + b"\0"
    if flg & 16:
        head += comment + b"\0"
    if flg & 2:
        head += struct.pack("<H", zlib.crc32(head) & 0xFFFF)
    return head + raw_deflate(data, level) + struct.pack("<II", zlib.crc32(data) if crc is None else crc,
                                                           len(data) if size is None else size)


def check_gunzip(ctx, label, blob, data):
    src = ctx.write(f"member{len(list(ctx.tmp.iterdir()))}.gz", blob)
    out = fresh(ctx, "plain")
    ran = f"gunzip {src.name} {out.name}"
    ctx.run("gunzip", src, out, about=label)
    got = ctx.read(out, ran)
    if got != data:
        raise Fail(f"`{ran}` gave the wrong bytes for {label} (header bytes: {hexs(blob[:24])} ...). "
                   f"Skip every optional header field the flag byte announces before the DEFLATE data starts.",
                   shown(data, 24) + f" ({len(data)} bytes)", shown(got, 24) + f" ({len(got)} bytes)")


def check_refused(ctx, label, blob):
    src = ctx.write(f"corrupt{len(list(ctx.tmp.iterdir()))}.gz", blob)
    out = fresh(ctx, "plain")
    ran = f"gunzip {src.name} {out.name}"
    res = ctx.run("gunzip", src, out, check=False, about=label)
    if res.code == 0:
        raise Fail(f"`{ran}` finished with exit code 0, but {label}. gunzip must compare the CRC32 and the size from the "
                   f"trailer with what it decoded and exit with a nonzero code when they differ.", "a nonzero exit code", "exit code 0")


def run(ctx):
    rng = ctx.rng
    # compress: files that real tools must be able to open
    check_gzip(ctx, "a tiny text", b"hello hello hello")
    check_gzip(ctx, "an empty file", b"")
    check_gzip(ctx, "one byte", bytes([rng.randrange(256)]))
    check_gzip(ctx, "every byte value", bytes(range(256)))
    text = gen_text(rng, rng.randrange(5000, 20000))
    check_gzip(ctx, "text", text)
    check_gzip(ctx, "random bytes", gen_random(rng, rng.randrange(1000, 5000)))
    check_gzip(ctx, "a long run", bytes([rng.randrange(256)]) * 50000)
    check_gzip(ctx, "text, runs and copies of about 100 KB", gen_mixed(rng, 100000))
    # decompress: header variants made by the tester
    check_gunzip(ctx, "a plain member with a 10 byte header", make_member(b"Hello gzip", 0), b"Hello gzip")
    py = gzip.compress(text)
    check_gunzip(ctx, "a file made by Python's gzip module", py, text)
    data = gen_mixed(rng, 6000)
    extra = bytes([65, 66, 4, 0, 0, 0, 0, 0])
    combos = [("FNAME (the original file name)", 8, {"name": b"notes.txt"}),
              ("FCOMMENT", 16, {"comment": b"made by a test"}),
              ("FEXTRA with zero bytes inside", 4, {"extra": extra}),
              ("an empty FEXTRA field", 4, {"extra": b""}),
              ("FHCRC (a header checksum)", 2, {}),
              ("FTEXT", 1, {}),
              ("every optional field together", 31, {"extra": extra, "name": b"a.txt", "comment": b"c"})]
    for _ in range(2):
        flg = rng.randrange(1, 32)
        combos.append((f"flags {flg:#04x} chosen at random", flg, {"extra": bytes(rng.randrange(256) for _ in range(rng.randrange(0, 30))),
                                                                      "name": b"file" + bytes([rng.randrange(97, 122)]),
                                                                      "comment": b"note"}))
    for label, flg, kw in combos:
        check_gunzip(ctx, label, make_member(data, flg, **kw), data)
    check_gunzip(ctx, "an empty file", make_member(b"", 0), b"")
    check_gunzip(ctx, "an empty file with a name", make_member(b"", 8, name=b"empty"), b"")
    big = gen_text(rng, 100000)
    check_gunzip(ctx, "100 KB of text", make_member(big, 8, name=b"big.txt"), big)
    # corrupted trailers
    good_member = make_member(data, 0)
    pos = len(good_member) - 8 + rng.randrange(4)
    flipped = bytearray(good_member)
    flipped[pos] ^= 1 << rng.randrange(8)
    check_refused(ctx, "one bit of the stored CRC32 is wrong", bytes(flipped))
    check_refused(ctx, "the stored CRC32 is wrong (data and size are right)", make_member(data, 8, name=b"x", crc=zlib.crc32(data) ^ 0xFFFF))
    check_refused(ctx, "the stored size is one too large", make_member(data, 0, size=len(data) + 1))
    check_refused(ctx, "the stored size is one too small", make_member(data, 0, size=len(data) - 1))
    check_refused(ctx, "the CRC32 of an empty file is wrong", make_member(b"", 0, crc=1))
    check_refused(ctx, "the CRC32 is stored in the wrong byte order", make_member(data, 0, crc=int.from_bytes(struct.pack("<I", zlib.crc32(data)), "big")))
    check_refused(ctx, "the stored size is wrong for a file with a name", make_member(text, 8, name=b"t.txt", size=len(text) + 256))
    # round trip with the learner's own programs
    for label, d in (("an empty file", b""), ("text", text), ("text, runs and copies", gen_mixed(rng, 30000))):
        blob = check_gzip(ctx, label, d)
        check_gunzip(ctx, f"your own gzip output for {label}", blob, d)
