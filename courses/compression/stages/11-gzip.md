## What you are building

The last piece. A `.gz` file is a DEFLATE stream with a small header in front and a small trailer behind. The header says what the file is. The trailer holds a checksum and the original size, so a damaged file is noticed instead of silently giving wrong bytes. The format is RFC 1952 and it is short.

You write two commands: `gzip` makes a `.gz` file with your compressor, and `gunzip` reads one, including files made by real tools, and checks them. You also write the checksum, **CRC32**, yourself, with no `zlib`.

## The idea

### The layout of one member

A gzip file is one or more **members**. You handle one. A member is:

1. A 10 byte header.
2. Optional header fields, depending on flags.
3. The raw DEFLATE stream.
4. An 8 byte trailer: the CRC32 of the original data, then the original size.

The header bytes, in order: `1f 8b` (the magic number that marks gzip), `08` (method: deflate), a flag byte, 4 bytes of modification time, one byte of extra flags and one byte naming the operating system. You may write 0 for the time and flags and 255 (unknown) for the system.

Every number in gzip with more than one byte is stored **low byte first** (little-endian). This holds for the CRC32, the size, the extra field length and the header CRC. The CRC32 `0x462d4818` is written as `18 48 2d 46`. This is the opposite of how you would write it down, and writing it the wrong way is the usual mistake. Python's `int.to_bytes` and `int.from_bytes` take a `byteorder` argument.

The size is the original length modulo 2 to the power 32. For files up to 100 KB that is just the length.

### The optional fields

The flag byte says which extra fields follow the 10 bytes. Bits from the lowest: `FTEXT` (1, no field), `FHCRC` (2), `FEXTRA` (4), `FNAME` (8), `FCOMMENT` (16). The fields come in this order, and RFC 1952 section 2.3 gives the picture:

- `FEXTRA`: 2 bytes giving a length, then that many bytes. The bytes can hold zeros, so do not look for a zero. Use the length.
- `FNAME`: the original file name, ended by a zero byte.
- `FCOMMENT`: a comment, ended by a zero byte.
- `FHCRC`: 2 bytes, the low 16 bits of the CRC32 of everything in the header before them. You must step over it. Checking it is a good idea, but the test does not require it.

Real tools often write `FNAME`. Your `gunzip` must skip all of them to find the DEFLATE data. Your `gzip` need not write any.

### CRC32

A CRC is a checksum built so that changing even one bit changes the result. RFC 1952 section 8, "Sample CRC Code", gives the exact procedure and the constant. Two things in it to notice: the running value starts with all bits set to 1, and is flipped again at the end. Also notice how it prepares a table of 256 values once, because working byte by byte from a table is quick.

Check values to test your function on:

- CRC32 of `123456789` is `0xCBF43926`.
- CRC32 of `hello` is `0x3610A686`.
- CRC32 of an empty file is 0.
- The table entry for byte value 1 is `0x77073096`.

### Checking, and refusing

`gunzip` decodes with your stage 10 inflate, takes the trailer after the end of the DEFLATE stream, and compares both numbers with the ones it computed. If either differs, exit with a nonzero code. Better not to leave an output file behind.

Also refuse a file that does not start with `1f 8b`, uses a method other than 8, or is too short.

## Your task

```
python main.py gzip IN OUT
python main.py gunzip IN OUT
```

`gzip` writes header, your stage 9 stream, trailer. `gunzip` reads any single member file.

Worked example, from the 9 byte file `abcabcabc`. One valid gzip file is these 36 bytes, in hex:

```
1f8b 0800 0000 0000 00ff
25c2 310d 0000 0083 30ad 1bfe 3d70 d074 a702
1848 2d46 0900 0000
```

Row 1 is the header. Row 2 is the DEFLATE data. Your own row 2 can differ. Row 3 is the trailer: CRC32 `0x462d4818` low byte first, then the size 9 as `09 00 00 00`. The empty file gives a 10 byte header, a DEFLATE stream and the trailer `00 00 00 00 00 00 00 00`.

### A sensible order

1. CRC32. Check the four values above.
2. `gzip`. Test the middle part with `zlib.decompress(data[10:-8], -15)`, and the whole file with `python -c "import gzip; print(gzip.decompress(open('out.gz','rb').read()))"`, which also checks the trailer.
3. `gunzip` of your own files.
4. `gunzip` of files from Python's `gzip.compress`, which are made with other tools than yours.
5. The optional fields and the refusals.

### Try it on a real file

Pick any text file `notes.txt`. Compress it with your program, then check it with tools you did not write:

```
python main.py gzip notes.txt notes.txt.gz
python -c "import gzip; open('check.txt','wb').write(gzip.decompress(open('notes.txt.gz','rb').read()))"
python -c "import filecmp; print(filecmp.cmp('notes.txt','check.txt',shallow=False))"
```

It should print `True`. If the `gzip` command exists on your system (Git Bash has it), `gzip -t notes.txt.gz` tests the file and prints nothing if all is fine, and `gzip -dc notes.txt.gz` prints the text. Now the other way: `python -c "import gzip; open('real.gz','wb').write(gzip.compress(open('notes.txt','rb').read()))"`, then `python main.py gunzip real.gz back.txt`. Yours will be a little bigger than gzip's, since zlib looks harder for matches.

You have built a compressor and decompressor from nothing: counting, Huffman lengths, bit packing, canonical codes, match finding, fixed and dynamic blocks, length limits, a decoder, a checksum and a file format. What real gzip adds is mostly speed, smarter match choice, and splitting into blocks as the data changes.

## How it is tested

For `gzip`, the test compresses 8 inputs, from a tiny text and the empty file to 100 KB of mixed data. It checks the magic number, method 8 and that no reserved flag bits are set, decodes the middle with zlib, compares the 8 trailer bytes with its own CRC32 and size, and has Python's `gzip` module open the file.

For `gunzip`, it builds members with each optional field alone and together, including an extra field with zero bytes inside, an empty extra field, a header checksum and random flag combinations, and a file made by Python's `gzip`. Output must equal the original. Then it damages trailers: one flipped CRC bit, a wrong CRC with right size, a size one too big or too small, a CRC with its bytes in the wrong order. Each must give a nonzero exit code. Last, your own `gzip` and `gunzip` must round trip.

## Common mistakes

- Storing the CRC32 high byte first.
- Never comparing the CRC32 or the size, or comparing only one.
- Assuming the header is always 10 bytes, so a file with a name gives garbage.
- Ending the extra field at the first zero byte instead of using its length.
- Computing the CRC32 of the compressed data. It is of the original.
- Writing the compressed size in the trailer.
- Not setting all bits at the start of the CRC, or not flipping them at the end.

## Explain it back

Why is the CRC32 taken over the original data and not the compressed bytes? What is gained by also storing the size?

## Going further

You are done with the tested part. The ideas below are not tested. Each one is a real limit of this project, and a good answer when someone asks "what would you do next?" Pick one and write down what you measured.

**One number against gzip.** Compress the same files with your program and with `gzip -6`, then compare the size and the time. Use a known set of files, such as the Silesia corpus or the [Canterbury corpus](https://corpus.canterbury.ac.nz/). Put both numbers in your README. Being slower in Python is expected; explain where the time goes with a profiler (`python -m cProfile`).

**Better matches.** zlib does not always take the longest match. It tries "lazy matching": it checks whether waiting one byte gives a longer match. Read `deflate.c` in zlib and add it. Measure how much smaller the files get.

**Use every core.** [pigz](https://zlib.net/pigz/) compresses one file on many cores at once, by cutting it into blocks. Try it in your program and measure the speedup.

**Fuzz your decoder.** Feed your `inflate` millions of random and damaged inputs and check that it never crashes or hangs, only exits with an error. Compare its answers with `zlib` on every input. Tools such as [Atheris](https://github.com/google/atheris) do this for Python.

**A newer format.** zstd and Brotli use the same ideas with better entropy coding. Read the [zstd format document](https://github.com/facebook/zstd/blob/dev/doc/zstd_compression_format.md) and decode one simple frame.
