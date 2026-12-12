"""Stage 3: writing and reading single bits.

Everything except Huffman codes is stored least significant bit first:
the first bit goes into the lowest bit of the first byte.
"""

def reverse_bits(value, count):
    """Reverse the lowest `count` bits of value."""
    return int(format(value, f"0{count}b")[::-1], 2) if count else 0


class BitWriter:
    def __init__(self):
        self.out = bytearray()
        self.pending = 0        # bits not yet written to out
        self.pending_count = 0  # how many bits are in `pending`

    def write_bits(self, value, count):
        """Write the lowest `count` bits of value, lowest bit first."""
        self.pending |= value << self.pending_count
        self.pending_count += count
        while self.pending_count >= 8:
            self.out.append(self.pending & 0xFF)
            self.pending >>= 8
            self.pending_count -= 8

    def write_code(self, code, length):
        """Write a Huffman code. These go most significant bit first."""
        self.write_bits(reverse_bits(code, length), length)

    def align(self):
        """Fill the rest of the current byte with zero bits."""
        if self.pending_count > 0:
            self.write_bits(0, 8 - self.pending_count)

    def write_bytes(self, data):
        """Write whole bytes. Only call this after align()."""
        self.out += data

    def getvalue(self):
        self.align()
        return bytes(self.out)


class BitReader:
    def __init__(self, data, start=0):
        self.data = data
        self.bit_pos = start * 8

    def read_bit(self):
        byte_index = self.bit_pos >> 3
        if byte_index >= len(self.data):
            raise ValueError("unexpected end of data")
        bit = (self.data[byte_index] >> (self.bit_pos & 7)) & 1
        self.bit_pos += 1
        return bit

    def read_bits(self, count):
        """Read `count` bits, lowest bit first, and return them as a number."""
        value = 0
        for i in range(count):
            value |= self.read_bit() << i
        return value

    def align(self):
        """Skip to the start of the next byte."""
        self.bit_pos = (self.bit_pos + 7) & ~7

    def read_bytes(self, count):
        """Read whole bytes. Only call this after align()."""
        start = self.bit_pos >> 3
        if start + count > len(self.data):
            raise ValueError("unexpected end of data")
        self.bit_pos += count * 8
        return self.data[start:start + count]

    def next_byte_index(self):
        """Index of the first byte that has not been touched."""
        return (self.bit_pos + 7) >> 3


def pack_bits(text):
    """'0'/'1' characters to bytes."""
    writer = BitWriter()
    for char in text:
        if char not in "01":
            raise ValueError(f"expected only 0 and 1, found {char!r}")
        writer.write_bits(int(char), 1)
    return writer.getvalue()


def unpack_bits(data, count):
    """The first `count` bits of data, as '0'/'1' characters."""
    reader = BitReader(data)
    return "".join(str(reader.read_bit()) for _ in range(count))


def run_pack(args):
    text = open(args[0], "rb").read().decode("ascii").strip()
    open(args[1], "wb").write(pack_bits(text))


def run_unpack(args):
    data = open(args[0], "rb").read()
    text = unpack_bits(data, int(args[2]))
    open(args[1], "wb").write(text.encode("ascii"))
