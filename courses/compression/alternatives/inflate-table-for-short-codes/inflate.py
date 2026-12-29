"""Stage 10: decompress DEFLATE (stored, fixed and dynamic blocks)."""
from bits import BitReader, reverse_bits
from codes import assign_codes
from deflate_fixed import FIXED_DIST_LENGTHS, FIXED_LITLEN_LENGTHS
from tables import (CODE_LENGTH_ORDER, DIST_BASE, DIST_EXTRA, END_OF_BLOCK,
                    LENGTH_BASE, LENGTH_EXTRA)

MAX_CODE_LENGTH = 15
TABLE_BITS = 8  # codes of up to this length are found in a table
REVERSED_BYTE = bytes(reverse_bits(value, 8) for value in range(256))


def check_lengths(lengths):
    """Raise ValueError unless these lengths make a code that DEFLATE allows. Returns how many codes each length has."""
    counts = [0] * (MAX_CODE_LENGTH + 1)
    for length in lengths:
        counts[length] += 1
    counts[0] = 0

    # Count the codes left over at each length. Below zero means more
    # codes than the bits can hold.
    left = 1
    for length in range(1, MAX_CODE_LENGTH + 1):
        left = (left << 1) - counts[length]
        if left < 0:
            raise ValueError("over-subscribed Huffman code")
    # A code with holes is only allowed when it is a single 1-bit code
    # (or empty), as RFC 1951 allows for the distance code.
    used = sum(counts)
    if left > 0 and used > 0 and not (used == 1 and counts[1] == 1):
        raise ValueError("incomplete Huffman code")
    return counts


class Decoder:
    """Decodes one canonical Huffman code. A table finds the codes of up to TABLE_BITS bits in one step. For the longer
    ones, the next 15 bits are compared with the end of the range that the codes of each length fill."""

    def __init__(self, lengths):
        counts = check_lengths(lengths)
        # Symbols ordered by length, then by value: the canonical order.
        self.symbols = sorted((s for s, n in enumerate(lengths) if n > 0), key=lambda s: (lengths[s], s))
        # For each length in use: the length, the first 15-bit number after its codes, and what to add to a code of
        # this length to get its place in self.symbols.
        self.ranges = []
        code = 0
        index = 0
        for length in range(1, MAX_CODE_LENGTH + 1):
            code <<= 1
            if counts[length] > 0:
                end = (code + counts[length]) << (MAX_CODE_LENGTH - length)
                self.ranges.append((length, end, index - code))
                code += counts[length]
                index += counts[length]

        codes = assign_codes(lengths)
        self.table = [None] * (1 << TABLE_BITS)
        for symbol in self.symbols:
            length = lengths[symbol]
            if length > TABLE_BITS:
                break
            # The entry goes to every index whose lowest `length` bits are this code.
            self.table[reverse_bits(codes[symbol], length)::1 << length] = \
                [(symbol, length)] * (1 << (TABLE_BITS - length))

    def decode(self, reader):
        ahead = reader.peek()
        entry = self.table[ahead & (1 << TABLE_BITS) - 1]
        if entry is not None:
            symbol, length = entry
            reader.skip(length)
            return symbol
        # The first bit of a Huffman code is its highest, so turn the next 15 bits around.
        window = REVERSED_BYTE[ahead & 0xFF] << 7 | REVERSED_BYTE[ahead >> 8 & 0x7F] >> 1
        for length, end, offset in self.ranges:
            if window < end:
                reader.skip(length)
                return self.symbols[(window >> (MAX_CODE_LENGTH - length)) + offset]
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

            # When distance < length, the copy also reads bytes that it has
            # just written: the same piece again and again.
            piece = out[-distance:][:length]
            out += (piece * (length // distance + 1))[:length]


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
