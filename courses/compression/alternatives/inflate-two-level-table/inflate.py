"""Stage 10: decompress DEFLATE (stored, fixed and dynamic blocks)."""
from bits import BitReader, reverse_bits
from codes import assign_codes
from deflate_fixed import FIXED_DIST_LENGTHS, FIXED_LITLEN_LENGTHS
from tables import (CODE_LENGTH_ORDER, DIST_BASE, DIST_EXTRA, END_OF_BLOCK,
                    LENGTH_BASE, LENGTH_EXTRA)

MAX_CODE_LENGTH = 15
ROOT_BITS = 9  # the first table has 2 ** ROOT_BITS entries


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
    """Decodes one canonical Huffman code with two levels of tables. An entry of the first table, found with the next
    ROOT_BITS bits, is (symbol, code length). For longer codes it is (second table, minus the bits it takes)."""

    def __init__(self, lengths):
        check_lengths(lengths)
        codes = assign_codes(lengths)
        self.root = [None] * (1 << ROOT_BITS)
        longer = {}  # first ROOT_BITS bits -> the codes that start with them
        for symbol, length in enumerate(lengths):
            if length == 0:
                continue
            bits = reverse_bits(codes[symbol], length)  # the first bit lowest, as in the stream
            if length <= ROOT_BITS:
                fill(self.root, bits, symbol, length)
            else:
                start = bits & (1 << ROOT_BITS) - 1
                longer.setdefault(start, []).append((bits >> ROOT_BITS, symbol, length - ROOT_BITS))
        for start, group in longer.items():
            width = max(rest for _, _, rest in group)
            second = [None] * (1 << width)
            for bits, symbol, rest in group:
                fill(second, bits, symbol, rest)
            self.root[start] = (second, -width)

    def decode(self, reader):
        ahead = reader.peek()
        entry = self.root[ahead & (1 << ROOT_BITS) - 1]
        if entry is None:
            raise ValueError("invalid Huffman code")
        symbol, length = entry
        if length < 0:
            second, width = symbol, -length
            symbol, length = second[ahead >> ROOT_BITS & (1 << width) - 1]
            length += ROOT_BITS
        reader.skip(length)
        return symbol


def fill(table, bits, symbol, length):
    """Put (symbol, length) at every index whose lowest `length` bits are `bits`. All places share one tuple."""
    table[bits::1 << length] = [(symbol, length)] * (len(table) >> length)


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
