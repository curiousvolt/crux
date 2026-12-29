"""A small gzip compressor and decompressor, written from scratch."""
import bisect
import heapq
import sys

LBASE = [3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258]
LEXT = [0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0]
DBASE = [1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537, 2049, 3073,
         4097, 6145, 8193, 12289, 16385, 24577]
DEXT = [0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13]
ORDER = [16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15]


def read_file(path):
    with open(path, "rb") as f:
        return f.read()


def write_file(path, data):
    with open(path, "wb") as f:
        f.write(data)


# ---------------------------------------------------------------- stage 1
def cmd_freq(args):
    data = read_file(args[0])
    counts = [0] * 256
    for b in data:
        counts[b] += 1
    lines = [f"{b} {c}" for b, c in enumerate(counts) if c]
    if lines:
        print("\n".join(lines))


# ---------------------------------------------------------------- stage 2
def count_dict(data):
    counts = {}
    for b in data:
        counts[b] = counts.get(b, 0) + 1
    return counts


def huffman_lengths(counts):
    """counts: symbol -> count (all above 0). Returns symbol -> code length."""
    syms = sorted(counts)
    if not syms:
        return {}
    if len(syms) == 1:
        return {syms[0]: 1}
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


def cmd_lengths(args):
    lens = huffman_lengths(count_dict(read_file(args[0])))
    lines = [f"{s} {lens[s]}" for s in sorted(lens)]
    if lines:
        print("\n".join(lines))


# ---------------------------------------------------------------- stage 3
def pack_bits(text):
    out = bytearray()
    for i in range(0, len(text), 8):
        chunk = text[i:i + 8]
        out.append(int(chunk[::-1], 2))
    return bytes(out)


def unpack_bits(data, n):
    text = "".join(format(b, "08b")[::-1] for b in data)
    return text[:n]


def cmd_pack(args):
    text = read_file(args[0]).decode("ascii").strip()
    write_file(args[1], pack_bits(text))


def cmd_unpack(args):
    data = read_file(args[0])
    write_file(args[1], unpack_bits(data, int(args[2])).encode("ascii"))


# ---------------------------------------------------------------- stage 4
def canonical_codes(lengths):
    """lengths: symbol -> length (0 means unused). Returns symbol -> bit string."""
    maxlen = max(lengths.values(), default=0)
    bl_count = [0] * (maxlen + 2)
    for l in lengths.values():
        if l:
            bl_count[l] += 1
    next_code = [0] * (maxlen + 2)
    code = 0
    for bits in range(1, maxlen + 1):
        code = (code + bl_count[bits - 1]) << 1
        next_code[bits] = code
    codes = {}
    for sym in sorted(lengths):
        l = lengths[sym]
        if l:
            codes[sym] = format(next_code[l], "0%db" % l)
            next_code[l] += 1
    return codes


def cmd_codes(args):
    lengths = {}
    for line in read_file(args[0]).decode("ascii").split("\n"):
        parts = line.split()
        if len(parts) == 2:
            lengths[int(parts[0])] = int(parts[1])
    codes = canonical_codes(lengths)
    lines = [f"{s} {codes[s]}" for s in sorted(codes)]
    if lines:
        print("\n".join(lines))


# ---------------------------------------------------------------- stage 5
def huff_encode(data):
    lens = huffman_lengths(count_dict(data))
    codes = canonical_codes(lens)
    header = len(data).to_bytes(4, "big") + bytes(lens.get(i, 0) for i in range(256))
    bits = "".join(codes[b] for b in data)
    return header + pack_bits(bits)


def huff_decode(blob):
    n = int.from_bytes(blob[:4], "big")
    lens = {i: l for i, l in enumerate(blob[4:260]) if l}
    table = {c: s for s, c in canonical_codes(lens).items()}
    payload = blob[260:]
    bits = unpack_bits(payload, 8 * len(payload))
    out = bytearray()
    cur = ""
    for ch in bits:
        if len(out) == n:
            break
        cur += ch
        if cur in table:
            out.append(table[cur])
            cur = ""
    if len(out) != n:
        raise ValueError("the encoded data ends too early")
    return bytes(out)


def cmd_huff_encode(args):
    write_file(args[1], huff_encode(read_file(args[0])))


def cmd_huff_decode(args):
    write_file(args[1], huff_decode(read_file(args[0])))


# ---------------------------------------------------------------- stage 6
def lz77(data):
    n = len(data)
    tokens = []
    head = {}

    def insert(p):
        if p + 2 < n:
            head.setdefault(data[p:p + 3], []).append(p)

    i = 0
    while i < n:
        best_len = 0
        best_dist = 0
        if i + 2 < n:
            cands = head.get(data[i:i + 3])
            if cands:
                maxl = min(258, n - i)
                for j in reversed(cands[-16:]):
                    d = i - j
                    if d > 32768:
                        break
                    if best_len and data[j + best_len] != data[i + best_len]:
                        continue
                    l = 0
                    while l < maxl and data[j + l] == data[i + l]:
                        l += 1
                    if l > best_len:
                        best_len = l
                        best_dist = d
                        if l == maxl:
                            break
        if best_len >= 3:
            tokens.append(("M", best_len, best_dist))
            for p in range(i, i + best_len):
                insert(p)
            i += best_len
        else:
            tokens.append(("L", data[i]))
            insert(i)
            i += 1
    return tokens


def cmd_lz77(args):
    lines = []
    for t in lz77(read_file(args[0])):
        if t[0] == "L":
            lines.append(f"L {t[1]}")
        else:
            lines.append(f"M {t[1]} {t[2]}")
    if lines:
        print("\n".join(lines))


# ---------------------------------------------------------------- stage 7
class BitWriter:
    def __init__(self):
        self.out = bytearray()
        self.acc = 0
        self.n = 0

    def bits(self, value, count):
        """Write count bits of value, lowest bit first."""
        self.acc |= value << self.n
        self.n += count
        while self.n >= 8:
            self.out.append(self.acc & 255)
            self.acc >>= 8
            self.n -= 8

    def code(self, text):
        """Write a Huffman code given as a bit string, first bit first."""
        self.bits(int(text[::-1], 2), len(text))

    def finish(self):
        if self.n:
            self.out.append(self.acc & 255)
            self.acc = 0
            self.n = 0
        return bytes(self.out)


FIXED_LIT = canonical_codes(dict(enumerate([8] * 144 + [9] * 112 + [7] * 24 + [8] * 8)))
FIXED_DIST = {i: format(i, "05b") for i in range(30)}


def length_sym(length):
    i = bisect.bisect_right(LBASE, length) - 1
    return 257 + i, LEXT[i], length - LBASE[i]


def dist_sym(dist):
    i = bisect.bisect_right(DBASE, dist) - 1
    return i, DEXT[i], dist - DBASE[i]


def write_tokens(bw, tokens, lit, dist):
    for t in tokens:
        if t[0] == "L":
            bw.code(lit[t[1]])
        else:
            sym, eb, ev = length_sym(t[1])
            bw.code(lit[sym])
            bw.bits(ev, eb)
            dsym, deb, dev = dist_sym(t[2])
            bw.code(dist[dsym])
            bw.bits(dev, deb)
    bw.code(lit[256])


def deflate_fixed(data):
    bw = BitWriter()
    bw.bits(1, 1)
    bw.bits(1, 2)
    write_tokens(bw, lz77(data), FIXED_LIT, FIXED_DIST)
    return bw.finish()


def cmd_deflate_fixed(args):
    write_file(args[1], deflate_fixed(read_file(args[0])))


# ---------------------------------------------------------------- stage 8
def limited_lengths(counts, maxlen):
    """Package-merge: best code lengths with no length above maxlen."""
    syms = sorted(counts, key=lambda s: (counts[s], s))
    n = len(syms)
    if n == 0:
        return {}
    if n == 1:
        return {syms[0]: 1}
    leaves = [(counts[s], [s]) for s in syms]
    prev = leaves[:]
    for _ in range(maxlen - 1):
        packages = [(prev[i][0] + prev[i + 1][0], prev[i][1] + prev[i + 1][1]) for i in range(0, len(prev) - 1, 2)]
        prev = sorted(leaves + packages, key=lambda x: x[0])
    length = {s: 0 for s in syms}
    for _, members in prev[:2 * n - 2]:
        for s in members:
            length[s] += 1
    return length


def cmd_limit(args):
    maxlen = int(args[0])
    counts = {}
    for line in read_file(args[1]).decode("ascii").split("\n"):
        parts = line.split()
        if len(parts) == 2:
            counts[int(parts[0])] = int(parts[1])
    lens = huffman_lengths(counts)
    if lens and max(lens.values()) > maxlen:
        lens = limited_lengths(counts, maxlen)
    lines = [f"{s} {lens[s]}" for s in sorted(lens)]
    if lines:
        print("\n".join(lines))


# ---------------------------------------------------------------- stage 9
def ensure_two(freq):
    """Make sure at least two symbols have a count, so the code is complete."""
    used = sum(1 for f in freq if f)
    for i in range(len(freq)):
        if used >= 2:
            break
        if not freq[i]:
            freq[i] = 1
            used += 1


def rle_lengths(seq):
    out = []
    i = 0
    while i < len(seq):
        v = seq[i]
        run = 1
        while i + run < len(seq) and seq[i + run] == v:
            run += 1
        i += run
        if v == 0:
            r = run
            while r >= 11:
                k = min(r, 138)
                out.append((18, 7, k - 11))
                r -= k
            if r >= 3:
                out.append((17, 3, r - 3))
                r = 0
            out.extend([(0, 0, 0)] * r)
        else:
            out.append((v, 0, 0))
            r = run - 1
            while r >= 3:
                k = min(r, 6)
                out.append((16, 2, k - 3))
                r -= k
            out.extend([(v, 0, 0)] * r)
    return out


def deflate_dynamic(data):
    tokens = lz77(data)
    bw = BitWriter()
    for i in range(0, max(len(tokens), 1), 1500):
        dynamic_block(bw, tokens[i:i + 1500], i + 1500 >= len(tokens))
    return bw.finish()


def dynamic_block(bw, tokens, last):
    lf = [0] * 286
    df = [0] * 30
    lf[256] = 1
    for t in tokens:
        if t[0] == "L":
            lf[t[1]] += 1
        else:
            lf[length_sym(t[1])[0]] += 1
            df[dist_sym(t[2])[0]] += 1
    ensure_two(lf)
    ensure_two(df)
    ll = limited_lengths({i: f for i, f in enumerate(lf) if f}, 15)
    dl = limited_lengths({i: f for i, f in enumerate(df) if f}, 15)
    llens = [ll.get(i, 0) for i in range(286)]
    dlens = [dl.get(i, 0) for i in range(30)]
    hlit = 286
    while hlit > 257 and llens[hlit - 1] == 0:
        hlit -= 1
    hdist = 30
    while hdist > 1 and dlens[hdist - 1] == 0:
        hdist -= 1
    rle = rle_lengths(llens[:hlit] + dlens[:hdist])
    cf = [0] * 19
    for s, _, _ in rle:
        cf[s] += 1
    ensure_two(cf)
    cl = limited_lengths({i: f for i, f in enumerate(cf) if f}, 7)
    clens = [cl.get(i, 0) for i in range(19)]
    hclen = 19
    while hclen > 4 and clens[ORDER[hclen - 1]] == 0:
        hclen -= 1
    bw.bits(int(last), 1)
    bw.bits(2, 2)
    bw.bits(hlit - 257, 5)
    bw.bits(hdist - 1, 5)
    bw.bits(hclen - 4, 4)
    for i in range(hclen):
        bw.bits(clens[ORDER[i]], 3)
    ccodes = canonical_codes(cl)
    for s, eb, ev in rle:
        bw.code(ccodes[s])
        bw.bits(ev, eb)
    write_tokens(bw, tokens, canonical_codes(ll), canonical_codes(dl))


def cmd_deflate(args):
    write_file(args[1], deflate_dynamic(read_file(args[0])))


# ---------------------------------------------------------------- stage 10
class Truncated(ValueError):
    pass


class BitReader:
    def __init__(self, data, start=0):
        self.data = data
        self.pos = start * 8

    def bit(self):
        byte = self.pos >> 3
        if byte >= len(self.data):
            raise Truncated("the data ends too early")
        b = (self.data[byte] >> (self.pos & 7)) & 1
        self.pos += 1
        return b

    def bits(self, n):
        v = 0
        for i in range(n):
            v |= self.bit() << i
        return v

    def align(self):
        self.pos = (self.pos + 7) & ~7


def build_decoder(lengths):
    """Table for codes of up to 9 bits, and a dict for the longer ones."""
    codes = canonical_codes({i: l for i, l in enumerate(lengths) if l})
    table, longer = [None] * 512, {}
    for s, c in codes.items():
        l, v = len(c), int(c[::-1], 2)
        if l <= 9:
            table[v::1 << l] = [(s, l)] * (512 >> l)
        else:
            longer[l, v] = s
    return table, longer


FIXED_LIT_DEC = build_decoder([8] * 144 + [9] * 112 + [7] * 24 + [8] * 8)
FIXED_DIST_DEC = build_decoder([5] * 30)


def decode_symbol(br, decoder):
    byte = br.pos >> 3
    ahead = int.from_bytes(br.data[byte:byte + 3], "little") >> (br.pos & 7)
    table, longer = decoder
    entry = table[ahead & 511]
    if entry is None:
        for l in range(10, 16):
            s = longer.get((l, ahead & ((1 << l) - 1)))
            if s is not None:
                entry = (s, l)
                break
        else:
            raise ValueError("invalid Huffman code")
    s, l = entry
    br.pos += l
    if br.pos > 8 * len(br.data):
        raise Truncated("the data ends too early")
    return s


def read_dynamic(br):
    hlit = br.bits(5) + 257
    hdist = br.bits(5) + 1
    hclen = br.bits(4) + 4
    cl = [0] * 19
    for i in range(hclen):
        cl[ORDER[i]] = br.bits(3)
    cltable = build_decoder(cl)
    lens = []
    while len(lens) < hlit + hdist:
        s = decode_symbol(br, cltable)
        if s < 16:
            lens.append(s)
        elif s == 16:
            if not lens:
                raise ValueError("repeat code with nothing to repeat")
            lens.extend([lens[-1]] * (3 + br.bits(2)))
        elif s == 17:
            lens.extend([0] * (3 + br.bits(3)))
        else:
            lens.extend([0] * (11 + br.bits(7)))
    if len(lens) > hlit + hdist:
        raise ValueError("code lengths run past the end of the table")
    return build_decoder(lens[:hlit]), build_decoder(lens[hlit:])


def inflate(data, out, start=0):
    """Decode raw DEFLATE from data[start:] into out. Returns the byte just after the stream."""
    br = BitReader(data, start)
    while True:
        final = br.bit()
        btype = br.bits(2)
        if btype == 0:
            br.align()
            b = br.pos >> 3
            if b + 4 > len(data):
                raise Truncated("the data ends too early")
            n = data[b] | (data[b + 1] << 8)
            nn = data[b + 2] | (data[b + 3] << 8)
            if n ^ nn != 0xFFFF:
                raise ValueError("stored block length check failed")
            if b + 4 + n > len(data):
                raise Truncated("the data ends too early")
            out += data[b + 4:b + 4 + n]
            br.pos = (b + 4 + n) * 8
        elif btype in (1, 2):
            if btype == 1:
                lit, dist = FIXED_LIT_DEC, FIXED_DIST_DEC
            else:
                lit, dist = read_dynamic(br)
            while True:
                sym = decode_symbol(br, lit)
                if sym < 256:
                    out.append(sym)
                elif sym == 256:
                    break
                else:
                    i = sym - 257
                    if i >= 29:
                        raise ValueError("invalid length code")
                    length = LBASE[i] + br.bits(LEXT[i])
                    ds = decode_symbol(br, dist)
                    if ds >= 30:
                        raise ValueError("invalid distance code")
                    d = DBASE[ds] + br.bits(DEXT[ds])
                    if d > len(out):
                        raise ValueError("distance reaches back before the start")
                    for _ in range(length):
                        out.append(out[-d])
        else:
            raise ValueError("invalid block type 3")
        if final:
            break
    return (br.pos + 7) >> 3


def cmd_inflate(args):
    blob = read_file(args[0])
    out = bytearray()
    try:
        inflate(blob, out)
    except ValueError as e:
        print("inflate failed: %s" % e, file=sys.stderr)
        sys.exit(1)
    write_file(args[1], bytes(out))


# ---------------------------------------------------------------- stage 11
CRC_TABLE = []
for _n in range(256):
    _c = _n
    for _k in range(8):
        _c = (_c >> 1) ^ 0xEDB88320 if _c & 1 else _c >> 1
    CRC_TABLE.append(_c)


def crc32(data):
    c = 0xFFFFFFFF
    for b in data:
        c = CRC_TABLE[(c ^ b) & 255] ^ (c >> 8)
    return c ^ 0xFFFFFFFF


def gzip_bytes(data):
    header = b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x00\xff"
    trailer = crc32(data).to_bytes(4, "little") + (len(data) & 0xFFFFFFFF).to_bytes(4, "little")
    return header + deflate_dynamic(data) + trailer


def gunzip_bytes(blob):
    if len(blob) < 18 or blob[0] != 0x1F or blob[1] != 0x8B:
        raise ValueError("not a gzip file")
    if blob[2] != 8:
        raise ValueError("unknown compression method")
    flg = blob[3]
    pos = 10
    if flg & 4:
        xlen = blob[pos] | (blob[pos + 1] << 8)
        pos += 2 + xlen
    if False:
        while blob[pos] != 0:
            pos += 1
        pos += 1
    if flg & 16:
        while blob[pos] != 0:
            pos += 1
        pos += 1
    if flg & 2:
        pos += 2
    out = bytearray()
    end = inflate(blob, out, pos)
    trailer = blob[end:end + 8]
    if len(trailer) < 8:
        raise ValueError("the gzip trailer is missing")
    stored_crc = int.from_bytes(trailer[:4], "little")
    stored_size = int.from_bytes(trailer[4:], "little")
    if crc32(out) != stored_crc:
        raise ValueError("CRC32 does not match")
    if len(out) & 0xFFFFFFFF != stored_size:
        raise ValueError("size does not match")
    return bytes(out)


def cmd_gzip(args):
    write_file(args[1], gzip_bytes(read_file(args[0])))


def cmd_gunzip(args):
    try:
        data = gunzip_bytes(read_file(args[0]))
    except (ValueError, IndexError) as e:
        print("gunzip failed: %s" % e, file=sys.stderr)
        sys.exit(1)
    write_file(args[1], data)


COMMANDS = {
    "freq": cmd_freq,
    "lengths": cmd_lengths,
    "pack": cmd_pack,
    "unpack": cmd_unpack,
    "codes": cmd_codes,
    "huff-encode": cmd_huff_encode,
    "huff-decode": cmd_huff_decode,
    "lz77": cmd_lz77,
    "deflate-fixed": cmd_deflate_fixed,
    "limit": cmd_limit,
    "deflate": cmd_deflate,
    "inflate": cmd_inflate,
    "gzip": cmd_gzip,
    "gunzip": cmd_gunzip,
}


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        print("usage: main.py COMMAND ARGS", file=sys.stderr)
        sys.exit(2)
    COMMANDS[sys.argv[1]](sys.argv[2:])


if __name__ == "__main__":
    main()
