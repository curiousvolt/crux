"""Stage 6: LZ77 tokens. Any valid match choice is accepted if it rebuilds the file and finds real repeats.

This file is self-contained (it only needs crux_test and the standard library).
It is built from shared pieces; edit with care.
"""
import heapq
import random
import re
import struct
import sys
import zlib
from bisect import bisect_right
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


def parse_tokens(res, ran):
    lines = res.lines()
    tokens = []
    for number, line in enumerate(lines, 1):
        m = re.fullmatch(r"L (\d+)", line)
        if m:
            tokens.append(("L", int(m.group(1))))
            continue
        m = re.fullmatch(r"M (\d+) (\d+)", line)
        if m:
            tokens.append(("M", int(m.group(1)), int(m.group(2))))
            continue
        raise Fail(f"`{ran}` printed a line that is neither `L byte` nor `M length distance` (line {number}: {line[:60]!r}).",
                   "lines like: L 97   or   M 3 4", cut_lines(lines))
    return lines, tokens


def decode_tokens(tokens, lines, ran):
    out = bytearray()
    covered = 0
    for number, t in enumerate(tokens, 1):
        if t[0] == "L":
            if t[1] > 255:
                raise Fail(f"Line {number}: `{lines[number - 1]}` is not a byte (0 to 255).", "L followed by 0..255", lines[number - 1])
            out.append(t[1])
        else:
            _, length, dist = t
            if not 3 <= length <= 258:
                raise Fail(f"Line {number}: `{lines[number - 1]}` has length {length}, but a match length must be 3 to 258.",
                           "length from 3 to 258", f"length {length}")
            if not 1 <= dist <= 32768:
                raise Fail(f"Line {number}: `{lines[number - 1]}` has distance {dist}, but a distance must be 1 to 32768.",
                           "distance from 1 to 32768", f"distance {dist}")
            if dist > len(out):
                raise Fail(f"Line {number}: `{lines[number - 1]}` points {dist} bytes back, but only {len(out)} bytes "
                           f"have been output so far.", f"distance at most {len(out)}", f"distance {dist}")
            for _ in range(length):
                out.append(out[-dist])
            covered += length
    return bytes(out), covered


def ref_cover(data):
    """Bytes covered by matches when a careful greedy search is used."""
    n = len(data)
    head = {}
    i = 0
    covered = 0

    def ins(p):
        if p + 2 < n:
            head.setdefault(data[p:p + 3], []).append(p)

    while i < n:
        best = 0
        if i + 2 < n:
            maxl = min(258, n - i)
            for j in reversed(head.get(data[i:i + 3], [])[-200:]):
                if i - j > 32768:
                    break
                l = 0
                while l < maxl and data[j + l] == data[i + l]:
                    l += 1
                best = max(best, l)
                if l == maxl:
                    break
        if best >= 3:
            for p in range(i, i + best):
                ins(p)
            covered += best
            i += best
        else:
            ins(i)
            i += 1
    return covered


def check(ctx, label, data, must_find=False, min_cover=None):
    path = ctx.write(f"input{len(list(ctx.tmp.iterdir()))}.bin", data)
    ran = f"lz77 {path.name}"
    res = ctx.run("lz77", path, about=label)
    lines, tokens = parse_tokens(res, ran)
    inp = f" The file holds {shown(data, 30)}." if len(data) <= 30 else ""
    got, covered = decode_tokens(tokens, lines, ran)
    if got != data:
        at = next((i for i in range(min(len(got), len(data))) if got[i] != data[i]), min(len(got), len(data)))
        raise Fail(f"Following your tokens for {label} does not rebuild the file (first difference at byte {at}; "
                   f"rebuilt {len(got)} bytes, file has {len(data)}).{inp} Check the match length and that "
                   f"the distance counts back from the current position.",
                   shown(data[at:at + 20]), shown(got[at:at + 20]), )
    need = min_cover
    if need is None and must_find:
        need = ref_cover(data) // 2
    if need and covered < need:
        raise Fail(f"Your tokens for {label} are correct but find too few repeats: only {covered} bytes are "
                   f"covered by matches, a simple search covers about {need * 2}. Look for the longest earlier copy.{inp}",
                   f"matches covering at least {need} bytes", f"{covered} bytes in matches ({len(tokens)} tokens)")


STEPS_LIMIT = 25    # decision: steps of the search for each byte (see the lesson)
SIZE_LIMIT = 1.4    # decision: the size of the tokens, as a multiple of the cheapest list there is
LOAD = 40000        # bytes in each of the two files

LENGTH_BASE = [3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195,
               227, 258]
LENGTH_EXTRA = [0] * 8 + [1] * 4 + [2] * 4 + [3] * 4 + [4] * 4 + [5] * 4 + [0]
DIST_BASE = [1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537, 2049, 3073,
             4097, 6145, 8193, 12289, 16385, 24577]
DIST_EXTRA = [0, 0] + [n // 2 for n in range(28)]


def length_bits(length):
    """Bits for a length in a fixed block: a code of 7 bits, or 8 from length 115 on, and the extra bits."""
    index = bisect_right(LENGTH_BASE, length) - 1
    return (7 if length < 115 else 8) + LENGTH_EXTRA[index]


def distance_bits(distance):
    return 5 + DIST_EXTRA[bisect_right(DIST_BASE, distance) - 1]


def token_bytes(tokens):
    """The size of the stream that stage 7 makes of these tokens: 3 bits of header, the tokens, 7 bits for the end."""
    bits = 10
    for token in tokens:
        if token[0] == "L":
            bits += 8 if token[1] < 144 else 9
        else:
            bits += length_bits(token[1]) + distance_bits(token[2])
    return (bits + 7) // 8


def fewest_bytes(data):
    """The smallest token_bytes() of any correct token list. cheapest[i] is the fewest bits for data[i:], found from
    the end of the file to its start. For each length only the nearest copy matters, because a longer distance never
    costs less."""
    size = len(data)
    cost_of_length = [0, 0, 0] + [length_bits(n) for n in range(3, 259)]
    cheapest = [0] * (size + 1)
    for i in range(size - 1, -1, -1):
        best = cheapest[i + 1] + (8 if data[i] < 144 else 9)
        longest = min(258, size - i)
        length = 2
        while length < longest:
            start = data.rfind(data[i:i + length + 1], max(0, i - 32768), i + length)  # the nearest longer copy
            if start < 0:
                break
            more = length + 1
            while more < longest and data[start + more] == data[i + more]:
                more += 1
            distance = distance_bits(i - start)
            best = min(best, min(cheapest[i + n] + cost_of_length[n] for n in range(length + 1, more + 1)) + distance)
            length = more
        cheapest[i] = best
    return (cheapest[0] + 10 + 7) // 8


def search_costs(ctx, label, name, data):
    path = ctx.write(name, data)
    ran = f"lz77 {path.name}"
    res = kit.counted(ctx, "steps", "lz77", path, about=label, searches=True)
    lines, tokens = parse_tokens(res, ran)
    got, _ = decode_tokens(tokens, lines, ran)
    if got != data:
        raise Fail(f"Following your tokens for {label} does not rebuild the file.", f"{len(data)} bytes, as in the file",
                   f"{len(got)} bytes")
    if res.searches:
        raise Fail(f"Your program searched the file with `{res.searches[0]}`. That call can look at the whole window in "
                   f"one step, so the count of steps would mean nothing. Find the earlier places with a table of your own.",
                   "no find, rfind, index, rindex or re", ", ".join(res.searches))
    ctx.measure(f"steps for each byte ({label})", res.steps / len(data), "steps", limit=STEPS_LIMIT,
                think="How many earlier places does your program compare for one position of this file, and how many "
                      "bytes at each of them?")
    floor = fewest_bytes(data)
    ctx.measure(f"size of the tokens ({label})", token_bytes(tokens), "bytes", floor, round(SIZE_LIMIT * floor),
                think="Which copies does your program never look at, and how much longer could they be?")


def run(ctx):
    rng = ctx.rng
    check(ctx, "a tiny repeating text", b"abcabcabc", must_find=True)
    check(ctx, "an empty file (print nothing)", b"")
    check(ctx, "one byte", bytes([rng.randrange(256)]))
    check(ctx, "two bytes", b"zz")
    check(ctx, "ten equal bytes (a match may overlap itself)", b"a" * 10, must_find=True)
    check(ctx, "a short repeating pattern", b"abcd" * 50, must_find=True)
    check(ctx, "1000 equal bytes", bytes([rng.randrange(256)]) * 1000, must_find=True)
    check(ctx, "a two-byte pattern repeated (distance 2, length 258)", b"ab" * 700, must_find=True)
    check(ctx, "every byte value once", bytes(range(256)))
    check(ctx, "random bytes", gen_random(rng, 3000))
    check(ctx, "text built from a few words", gen_text(rng, rng.randrange(8000, 20000)), must_find=True)
    block = gen_random(rng, 300)
    check(ctx, "a random block repeated after about 900 bytes", block + gen_random(rng, 600) + block, min_cover=150)
    check(ctx, "text, runs and copies", gen_mixed(rng, 12000), must_find=True)
    check(ctx, "a copy exactly 32768 bytes back (allowed)", gen_far(rng, 32768))
    check(ctx, "a copy 32769 bytes back (too far, must not be used)", gen_far(rng, 32769))
    check(ctx, "a copy 31000 bytes back", gen_far(rng, 31000))
    check(ctx, "a long run of 40000 equal bytes", bytes([rng.randrange(256)]) * 40000, must_find=True)
    search_costs(ctx, "access log", "access.log", kit.access_log(rng, LOAD))
    search_costs(ctx, "status table", "status.txt", kit.status_table(rng, LOAD))
