"""Stage 9: DEFLATE with our own Huffman codes (block type 10)."""
from bits import BitWriter
from deflate_fixed import make_table, write_tokens
from limit import limit_lengths
from lz77 import find_tokens
from tables import CODE_LENGTH_ORDER, END_OF_BLOCK, length_code, distance_code

PIECE_TOKENS = 512  # the tokens are looked at in pieces of this size
FAR = 0.5           # how different the mixture of a piece must be for a new block to start
MOST_TOKENS = 12000 # a block never holds more than this


def code_lengths(counts, max_length):
    """Code length for each position of the list `counts` (0 = unused).

    The result is always a complete code with at least two symbols, which
    every decoder accepts. A symbol is added with count 1 if needed.
    """
    used = {symbol: count for symbol, count in enumerate(counts) if count > 0}
    spare = 0
    while len(used) < 2:
        if spare not in used:
            used[spare] = 1
        spare += 1
    lengths = limit_lengths(used, max_length)
    return [lengths.get(symbol, 0) for symbol in range(len(counts))]


def used_length(lengths, minimum):
    """How many entries to send: drop trailing zeros, but keep at least `minimum`."""
    count = len(lengths)
    while count > minimum and lengths[count - 1] == 0:
        count -= 1
    return count


def run_length_encode(lengths):
    """Squeeze a list of code lengths using symbols 16, 17 and 18.

    Returns (symbol, extra bit count, extra bit value) items.
      0-15  a plain length
      16    repeat the previous length 3-6 times (2 extra bits)
      17    repeat zero 3-10 times (3 extra bits)
      18    repeat zero 11-138 times (7 extra bits)
    """
    items = []
    i = 0
    while i < len(lengths):
        value = lengths[i]
        run = 1
        while i + run < len(lengths) and lengths[i + run] == value:
            run += 1
        i += run

        if value == 0:
            while run >= 3:
                n = min(run, 138)
                if n >= 11:
                    items.append((18, 7, n - 11))
                else:
                    n = min(n, 10)
                    items.append((17, 3, n - 3))
                run -= n
        else:
            items.append((value, 0, 0))
            run -= 1
            while run >= 3:
                n = min(run, 6)
                items.append((16, 2, n - 3))
                run -= n
        for _ in range(run):  # one or two left over: write them plainly
            items.append((value, 0, 0))
    return items


def write_block(writer, tokens, is_last):
    """One dynamic block: count the symbols, fit the codes, send the code lengths, then the tokens."""
    litlen_counts = [0] * 286
    dist_counts = [0] * 30
    litlen_counts[END_OF_BLOCK] = 1
    for token in tokens:
        if token[0] == "L":
            litlen_counts[token[1]] += 1
        else:
            litlen_counts[length_code(token[1])[0]] += 1
            dist_counts[distance_code(token[2])[0]] += 1

    litlen_lengths = code_lengths(litlen_counts, 15)
    dist_lengths = code_lengths(dist_counts, 15)

    # Trailing unused codes are not sent. At least 257 and 1 must be.
    hlit = used_length(litlen_lengths, 257)
    hdist = used_length(dist_lengths, 1)

    # The two length lists are squeezed as one list, so a run may cross over.
    items = run_length_encode(litlen_lengths[:hlit] + dist_lengths[:hdist])

    cl_counts = [0] * 19
    for symbol, _, _ in items:
        cl_counts[symbol] += 1
    cl_lengths = code_lengths(cl_counts, 7)
    cl_table = make_table(cl_lengths)

    hclen = 19
    while hclen > 4 and cl_lengths[CODE_LENGTH_ORDER[hclen - 1]] == 0:
        hclen -= 1

    writer.write_bits(int(is_last), 1)  # BFINAL
    writer.write_bits(2, 2)             # BTYPE 10: dynamic codes
    writer.write_bits(hlit - 257, 5)
    writer.write_bits(hdist - 1, 5)
    writer.write_bits(hclen - 4, 4)
    for symbol in CODE_LENGTH_ORDER[:hclen]:
        writer.write_bits(cl_lengths[symbol], 3)
    for symbol, extra_count, extra_value in items:
        writer.write_code(*cl_table[symbol])
        writer.write_bits(extra_value, extra_count)

    write_tokens(writer, tokens, make_table(litlen_lengths), make_table(dist_lengths))


def kind(token):
    """One of 40 groups for a token: literals by their upper five bits, matches by their length."""
    if token[0] == "L":
        return token[1] >> 3
    return 32 + min(token[1].bit_length() - 2, 7)


def cut_places(tokens):
    """Where to end a block, as numbers of tokens. The tokens are read in pieces of PIECE_TOKENS. When the mixture of
    a piece is far from the mixture of the block so far, the block ends before that piece. It also ends before it
    would hold more than MOST_TOKENS."""
    cuts = []
    block = [0] * 40
    block_size = 0
    for start in range(0, len(tokens), PIECE_TOKENS):
        piece = [0] * 40
        for token in tokens[start:start + PIECE_TOKENS]:
            piece[kind(token)] += 1
        size = sum(piece)
        if block_size > 0:
            # 0 when both mixtures are the same, 2 when they have nothing in common
            distance = sum(abs(a / size - b / block_size) for a, b in zip(piece, block))
            if distance > FAR or block_size + size > MOST_TOKENS:
                cuts.append(start)
                block = [0] * 40
                block_size = 0
        block = [a + b for a, b in zip(piece, block)]
        block_size += size
    return cuts


def deflate_dynamic(data):
    tokens = find_tokens(data)
    writer = BitWriter()
    start = 0
    for end in cut_places(tokens):
        write_block(writer, tokens[start:end], is_last=False)
        start = end
    write_block(writer, tokens[start:], is_last=True)
    return writer.getvalue()


def run_deflate(args):
    data = open(args[0], "rb").read()
    open(args[1], "wb").write(deflate_dynamic(data))
