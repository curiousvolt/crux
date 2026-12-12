"""The length and distance tables from RFC 1951, section 3.2.5."""

# For length codes 257..285: the smallest length, and the extra bits that follow.
LENGTH_BASE = [3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31,
               35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258]
LENGTH_EXTRA = [0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2,
                3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0]

# For distance codes 0..29.
DIST_BASE = [1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193,
             257, 385, 513, 769, 1025, 1537, 2049, 3073, 4097, 6145,
             8193, 12289, 16385, 24577]
DIST_EXTRA = [0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6,
              7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13]

END_OF_BLOCK = 256

# The order in which a dynamic block stores the lengths of the code length code.
CODE_LENGTH_ORDER = [16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15]


def length_code(length):
    """Return (code number 257..285, extra bit count, extra bit value)."""
    # Search from the top so that 258 picks code 285, not code 284 + 31.
    for index in range(len(LENGTH_BASE) - 1, -1, -1):
        if LENGTH_BASE[index] <= length:
            return 257 + index, LENGTH_EXTRA[index], length - LENGTH_BASE[index]
    raise ValueError(f"bad match length {length}")


def distance_code(distance):
    """Return (code number 0..29, extra bit count, extra bit value)."""
    for index in range(len(DIST_BASE) - 1, -1, -1):
        if DIST_BASE[index] <= distance:
            return index, DIST_EXTRA[index], distance - DIST_BASE[index]
    raise ValueError(f"bad match distance {distance}")
