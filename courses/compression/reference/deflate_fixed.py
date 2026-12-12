"""Stage 7: DEFLATE with the fixed Huffman codes (block type 01)."""
from bits import BitWriter
from codes import assign_codes
from lz77 import find_tokens
from tables import END_OF_BLOCK, length_code, distance_code

# RFC 1951, section 3.2.6
FIXED_LITLEN_LENGTHS = [8] * 144 + [9] * 112 + [7] * 24 + [8] * 8
# Codes 30 and 31 exist in the table but are never valid in a stream.
FIXED_DIST_LENGTHS = [5] * 32


def make_table(lengths):
    """List of (code, length) for every symbol."""
    return list(zip(assign_codes(lengths), lengths))


def write_tokens(writer, tokens, litlen_table, dist_table):
    """Write every token, then the end-of-block symbol."""
    for token in tokens:
        if token[0] == "L":
            writer.write_code(*litlen_table[token[1]])
        else:
            symbol, extra_count, extra_value = length_code(token[1])
            writer.write_code(*litlen_table[symbol])
            writer.write_bits(extra_value, extra_count)
            symbol, extra_count, extra_value = distance_code(token[2])
            writer.write_code(*dist_table[symbol])
            writer.write_bits(extra_value, extra_count)
    writer.write_code(*litlen_table[END_OF_BLOCK])


def deflate_fixed(data):
    writer = BitWriter()
    writer.write_bits(1, 1)  # BFINAL: this is the last block
    writer.write_bits(1, 2)  # BTYPE 01: fixed codes
    write_tokens(writer, find_tokens(data),
                 make_table(FIXED_LITLEN_LENGTHS), make_table(FIXED_DIST_LENGTHS))
    return writer.getvalue()


def run_deflate_fixed(args):
    data = open(args[0], "rb").read()
    open(args[1], "wb").write(deflate_fixed(data))
