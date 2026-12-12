"""Stage 5: compress a whole file with Huffman codes.

File layout (our own, not DEFLATE):
  4 bytes  number of original bytes, little endian
  256 bytes  code length of each byte value (0 = does not occur)
  the codes, packed with BitWriter
"""
from bits import BitWriter, BitReader
from codes import assign_codes
from frequencies import count_bytes
from lengths import huffman_lengths


def huffman_encode(data):
    counts = {b: c for b, c in enumerate(count_bytes(data)) if c > 0}
    length_of = huffman_lengths(counts) if counts else {}
    lengths = [length_of.get(b, 0) for b in range(256)]
    codes = assign_codes(lengths)

    writer = BitWriter()
    for byte in data:
        writer.write_code(codes[byte], lengths[byte])
    header = len(data).to_bytes(4, "little") + bytes(lengths)
    return header + writer.getvalue()


def huffman_decode(blob):
    if len(blob) < 260:
        raise ValueError("file too short to hold the header")
    size = int.from_bytes(blob[:4], "little")
    lengths = list(blob[4:260])
    codes = assign_codes(lengths)
    symbol_of = {(lengths[b], codes[b]): b for b in range(256) if lengths[b] > 0}
    longest = max(lengths)

    reader = BitReader(blob, start=260)
    out = bytearray()
    while len(out) < size:
        code = 0
        length = 0
        while (length, code) not in symbol_of:
            if length >= longest:
                raise ValueError("bit pattern is not a valid code")
            code = (code << 1) | reader.read_bit()
            length += 1
        out.append(symbol_of[(length, code)])
    return bytes(out)


def run_huff_encode(args):
    data = open(args[0], "rb").read()
    open(args[1], "wb").write(huffman_encode(data))


def run_huff_decode(args):
    blob = open(args[0], "rb").read()
    open(args[1], "wb").write(huffman_decode(blob))
