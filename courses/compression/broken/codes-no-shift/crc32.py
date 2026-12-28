"""CRC-32 as used by gzip (RFC 1952, section 8)."""


def make_table():
    table = []
    for n in range(256):
        value = n
        for _ in range(8):
            if value & 1:
                value = (value >> 1) ^ 0xEDB88320
            else:
                value >>= 1
        table.append(value)
    return table


TABLE = make_table()


def crc32(data, start=0):
    value = start ^ 0xFFFFFFFF
    for byte in data:
        value = TABLE[(value ^ byte) & 0xFF] ^ (value >> 8)
    return value ^ 0xFFFFFFFF
