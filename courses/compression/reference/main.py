"""Command dispatch only. Each command lives in the module for its stage."""
import sys

from bits import run_pack, run_unpack
from codes import run_codes
from deflate import run_deflate
from deflate_fixed import run_deflate_fixed
from frequencies import run_freq
from gzipfile import run_gunzip, run_gzip
from huffman import run_huff_decode, run_huff_encode
from inflate import run_inflate
from lengths import run_lengths
from limit import run_limit
from lz77 import run_lz77

COMMANDS = {
    "freq": run_freq,
    "lengths": run_lengths,
    "pack": run_pack,
    "unpack": run_unpack,
    "codes": run_codes,
    "huff-encode": run_huff_encode,
    "huff-decode": run_huff_decode,
    "lz77": run_lz77,
    "deflate-fixed": run_deflate_fixed,
    "limit": run_limit,
    "deflate": run_deflate,
    "inflate": run_inflate,
    "gzip": run_gzip,
    "gunzip": run_gunzip,
}


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        print("usage: main.py COMMAND ARGS...  commands: " + " ".join(COMMANDS), file=sys.stderr)
        return 2
    try:
        COMMANDS[sys.argv[1]](sys.argv[2:])
    except (ValueError, OSError, IndexError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
