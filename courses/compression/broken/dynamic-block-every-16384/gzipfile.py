"""Stage 11: the gzip file format (RFC 1952), one member."""
from crc32 import crc32
from deflate import deflate_dynamic
from inflate import inflate

FTEXT, FHCRC, FEXTRA, FNAME, FCOMMENT = 1, 2, 4, 8, 16


def gzip_compress(data):
    header = bytes([
        0x1F, 0x8B,  # magic number
        8,           # method: deflate
        0,           # flags: no optional fields
        0, 0, 0, 0,  # modification time: not given
        0,           # extra flags
        255,         # operating system: unknown
    ])
    trailer = crc32(data).to_bytes(4, "little") + (len(data) & 0xFFFFFFFF).to_bytes(4, "little")
    return header + deflate_dynamic(data) + trailer


def skip_header(blob):
    """Check the header and return the index where the DEFLATE data starts."""
    if len(blob) < 10:
        raise ValueError("file too short for a gzip header")
    if blob[0] != 0x1F or blob[1] != 0x8B:
        raise ValueError("not a gzip file (wrong magic number)")
    if blob[2] != 8:
        raise ValueError("unknown compression method")
    flags = blob[3]
    if flags & 0xE0:
        raise ValueError("reserved header flags are set")

    pos = 10
    if flags & FEXTRA:
        if pos + 2 > len(blob):
            raise ValueError("truncated header")
        pos += 2 + int.from_bytes(blob[pos:pos + 2], "little")
    for flag in (FNAME, FCOMMENT):
        if flags & flag:
            end = blob.find(b"\x00", pos)
            if end < 0:
                raise ValueError("truncated header")
            pos = end + 1
    if flags & FHCRC:
        if pos + 2 > len(blob):
            raise ValueError("truncated header")
        if int.from_bytes(blob[pos:pos + 2], "little") != crc32(blob[:pos]) & 0xFFFF:
            raise ValueError("header checksum is wrong")
        pos += 2
    if pos > len(blob):
        raise ValueError("truncated header")
    return pos


def gzip_decompress(blob):
    data, end = inflate(blob, skip_header(blob))
    trailer = blob[end:end + 8]
    if len(trailer) < 8:
        raise ValueError("missing gzip trailer")
    if len(blob) > end + 8:
        raise ValueError("extra data after the gzip member")
    if int.from_bytes(trailer[:4], "little") != crc32(data):
        raise ValueError("CRC32 does not match")
    if int.from_bytes(trailer[4:], "little") != len(data) & 0xFFFFFFFF:
        raise ValueError("size does not match")
    return data


def run_gzip(args):
    data = open(args[0], "rb").read()
    open(args[1], "wb").write(gzip_compress(data))


def run_gunzip(args):
    blob = open(args[0], "rb").read()
    open(args[1], "wb").write(gzip_decompress(blob))
