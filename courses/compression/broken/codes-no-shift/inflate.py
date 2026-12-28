"""Stage 10: decompress DEFLATE (stored, fixed and dynamic blocks)."""
from bits import BitReader
from deflate_fixed import FIXED_DIST_LENGTHS, FIXED_LITLEN_LENGTHS
from tables import (CODE_LENGTH_ORDER, DIST_BASE, DIST_EXTRA, END_OF_BLOCK,
                    LENGTH_BASE, LENGTH_EXTRA)

MAX_CODE_LENGTH = 15


class Decoder:
    """Decodes one canonical Huffman code, one bit at a time."""

    def __init__(self, lengths):
        self.counts = [0] * (MAX_CODE_LENGTH + 1)
        for length in lengths:
            self.counts[length] += 1
        self.counts[0] = 0
        used = sum(self.counts)

        # Count the codes left over at each length. Below zero means more
        # codes than the bits can hold.
        left = 1
        for length in range(1, MAX_CODE_LENGTH + 1):
            left = (left << 1) - self.counts[length]
            if left < 0:
                raise ValueError("over-subscribed Huffman code")
        # A code with holes is only allowed when it is a single 1-bit code
        # (or empty), as RFC 1951 allows for the distance code.
        if left > 0 and used > 0 and not (used == 1 and self.counts[1] == 1):
            raise ValueError("incomplete Huffman code")

        # Symbols ordered by length, then by value: the canonical order.
        self.symbols = sorted((s for s, n in enumerate(lengths) if n > 0),
                              key=lambda s: (lengths[s], s))

    def decode(self, reader):
        code = 0    # bits read so far
        first = 0   # first code of the current length
        index = 0   # position in self.symbols of that first code
        for length in range(1, MAX_CODE_LENGTH + 1):
            code |= reader.read_bit()
            count = self.counts[length]
            if code - count < first:
                return self.symbols[index + (code - first)]
            index += count
            first = (first + count) << 1
            code <<= 1
        raise ValueError("invalid Huffman code")


def read_dynamic_decoders(reader):
    hlit = reader.read_bits(5) + 257
    hdist = reader.read_bits(5) + 1
    hclen = reader.read_bits(4) + 4
    if hlit > 286 or hdist > 30:
        raise ValueError("too many codes in dynamic block header")

    cl_lengths = [0] * 19
    for symbol in CODE_LENGTH_ORDER[:hclen]:
        cl_lengths[symbol] = reader.read_bits(3)
    cl_decoder = Decoder(cl_lengths)

    lengths = []
    while len(lengths) < hlit + hdist:
        symbol = cl_decoder.decode(reader)
        if symbol < 16:
            lengths.append(symbol)
            continue
        if symbol == 16:
            if not lengths:
                raise ValueError("repeat with nothing to repeat")
            value = lengths[-1]
            repeat = 3 + reader.read_bits(2)
        elif symbol == 17:
            value = 0
            repeat = 3 + reader.read_bits(3)
        else:
            value = 0
            repeat = 11 + reader.read_bits(7)
        if len(lengths) + repeat > hlit + hdist:
            raise ValueError("code lengths run past the end")
        lengths += [value] * repeat

    if lengths[END_OF_BLOCK] == 0:
        raise ValueError("block has no end-of-block code")
    return Decoder(lengths[:hlit]), Decoder(lengths[hlit:])


def inflate_block_data(reader, out, litlen_decoder, dist_decoder):
    while True:
        symbol = litlen_decoder.decode(reader)
        if symbol < END_OF_BLOCK:
            out.append(symbol)
        elif symbol == END_OF_BLOCK:
            return
        else:
            index = symbol - 257
            if index >= len(LENGTH_BASE):
                raise ValueError("invalid length code")
            length = LENGTH_BASE[index] + reader.read_bits(LENGTH_EXTRA[index])

            index = dist_decoder.decode(reader)
            if index >= len(DIST_BASE):
                raise ValueError("invalid distance code")
            distance = DIST_BASE[index] + reader.read_bits(DIST_EXTRA[index])
            if distance > len(out):
                raise ValueError("distance reaches before the start of the data")

            # Copy one byte at a time: when distance < length the copy
            # reads bytes it has just written.
            for _ in range(length):
                out.append(out[-distance])


def inflate(data, start=0):
    """Decode raw DEFLATE beginning at data[start].

    Returns (decoded bytes, index of the first byte after the stream).
    """
    reader = BitReader(data, start)
    out = bytearray()
    fixed = None
    while True:
        is_last = reader.read_bit()
        block_type = reader.read_bits(2)
        if block_type == 0:
            reader.align()
            length = int.from_bytes(reader.read_bytes(2), "little")
            check = int.from_bytes(reader.read_bytes(2), "little")
            if length != check ^ 0xFFFF:
                raise ValueError("stored block length does not match its complement")
            out += reader.read_bytes(length)
        elif block_type == 1:
            if fixed is None:
                fixed = (Decoder(FIXED_LITLEN_LENGTHS), Decoder(FIXED_DIST_LENGTHS))
            inflate_block_data(reader, out, *fixed)
        elif block_type == 2:
            inflate_block_data(reader, out, *read_dynamic_decoders(reader))
        else:
            raise ValueError("reserved block type 3")
        if is_last:
            return bytes(out), reader.next_byte_index()


def run_inflate(args):
    data = open(args[0], "rb").read()
    out, _ = inflate(data)
    open(args[1], "wb").write(out)
