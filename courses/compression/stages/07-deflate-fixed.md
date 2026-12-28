## What you are building

You now join the pieces into a real compressed file format. **DEFLATE** is the format inside gzip, zip and PNG, defined in RFC 1951. This stage writes a **raw DEFLATE stream**: only the compressed data, with no gzip or zlib wrapper. Python's `zlib` module can read it, and you will use that to check your work. Your program must not import `zlib`. Using it in a separate command line check, as shown below, is fine.

You use the simplest kind of block, which has the Huffman codes built into the format, so nothing about the codes is stored.

## The idea

A stream is a series of **blocks**. Every block starts with 3 bits:

1. `BFINAL`: 1 if this is the last block.
2. `BTYPE`, 2 bits: 00 stored, 01 fixed codes, 10 dynamic codes, 11 invalid. You write 01.

Then come the symbols, then the end of the block. After the last block the final byte is filled with zero bits.

### Bit order, the main trap

Stage 3 taught you that bits go into a byte starting from the lowest place. That holds for every number in DEFLATE: `BFINAL`, `BTYPE`, and the extra bits below. A number is written with its lowest bit first. So `BTYPE` 01 (the number 1) is written as the bit 1, then the bit 0.

**Huffman codes are the exception.** A code is a bit string like `10010001` and its first bit is the one on the left. Write that left bit first. In effect the code is stored reversed as a number. Mixing these up is the most common reason `zlib` rejects the first attempt. RFC 1951 section 3.1.1 states the rules in three bullet points.

Section 3.2.5 also says the extra bits are a "machine integer stored with the most-significant bit first", and its example is hard to read. The rule that settles it is in section 3.1.1: data elements other than Huffman codes are packed starting with the least-significant bit. Extra bits are such elements, so they are written lowest bit first, the same as `BTYPE`. zlib's `BITS(n)` macro in inflate.c takes the low bits of its bit buffer, and the puff.c decoder's `bits()` reads the same way, so follow section 3.1.1.

### The alphabets

Literals and lengths share one alphabet, numbered 0 to 285:

- 0 to 255: a literal byte.
- 256: **end of block**. Every block must end with it. Without it a decoder runs on past the data.
- 257 to 285: a match length. Each code stands for a range of lengths, followed by a few **extra bits** that say where in the range. For example length 3 is code 257 with no extra bits, and length 11 is code 265 with one extra bit (value 0).

Length 258 has its own code, 285, with no extra bits. Code 284 covers only 227 to 257. A lookup that just finds the last base value that fits may give 284 with extra value 31, which is wrong. Use 285 and write no extra bits after it.

Distances use a second alphabet, again with extra bits. Codes 0 to 29 carry data; codes 30 and 31 are in the 5-bit table of RFC 1951 section 3.2.6 but never occur in a stream. Distance 1 is code 0. Distance 5 is code 4 with one extra bit (value 0). Distance 32768 is code 29 with 13 extra bits, all ones.

The tables are in RFC 1951 section 3.2.5. Copy them with care, and test your lookup against the numbers above.

Order inside a match: length code, its extra bits, distance code, its extra bits.

### The fixed codes

Section 3.2.6 gives the code lengths: they depend only on the symbol number. Feed those lengths to your stage 4 code builder and you get the codes. Distance codes are all 5 bits long and are Huffman codes too, so they also go most significant bit first. Their extra bits do not.

## Your task

```
python main.py deflate-fixed IN OUT
```

Run your stage 6 search, then write one block with `BFINAL` 1 and `BTYPE` 01, then the symbols, then 256. Pad the last byte with zeros. Everything goes in one block, even for 100000 bytes.

Worked example. The file `a` (one byte, 97):

- `BFINAL` 1, `BTYPE` 01 gives the bits `1`, `1`, `0`.
- The literal 97 has an 8 bit code, `10010001`.
- The end of block 256 has a 7 bit code, all zeros.
- 3 + 8 + 7 = 18 bits, which fill three bytes.

The file is `4b 04 00` (hex). Check the first byte: the first five bits written after the header begin `1 0 0 1 0`, so the byte's bits from lowest are `1 1 0 1 0 0 1 0`, which is `01001011`, or `4b`. The empty file gives `03 00`. Do the same kind of check for `abcabcabc` with zlib.

Check any output by hand:

```
python -c "import zlib; print(zlib.decompress(open('out.bin','rb').read(), -15))"
```

The `-15` means "raw DEFLATE, no wrapper". When something is wrong, zlib names the problem, for example `invalid distance too far back`, which suggests a wrong bit order.

### A sensible order

1. The empty file: write the 3 header bits and 256. Compare with `03 00`.
2. Literals only. Turn off matches and test texts and the 256 byte file with every value (values 144 and up use 9 bit codes).
3. Matches with lengths 3 to 10 and small distances, which have no extra bits for length.
4. All extra bits, then length 258 and distance 32768.

## How it is tested

The test runs your command on 19 inputs and lets zlib decode each result. The stream must be complete, with no bytes left over, and decode to the original. The test also reads your block headers and requires every block to be type 01. It rejects output more than about twice the size zlib's own fixed encoder produces, so you must really use matches. Inputs include one byte, empty, ten equal bytes, every byte value once, a 258 byte block repeated, 259 equal bytes, copies 4097, 24577 and exactly 32768 bytes back, 100000 equal bytes and 60 KB of text.

## Common mistakes

- Writing Huffman codes in the wrong bit order, or extra bits in the Huffman order.
- Writing 5 extra bits after code 285.
- Missing the end of block code.
- Writing `BTYPE` as the bits `0`, `1` instead of `1`, `0`. The number 1 goes lowest bit first.
- A wrong table value, most often one off by one in the distance table. Test each code at both ends of its range.
- Splitting 258 as 257 plus one byte, or forgetting that 258 needs code 285.
- Not padding the last byte.

## How real tools do it

Fixed codes need no table in the file, so they are cheap for tiny or oddly shaped input. zlib uses a fixed block whenever it is smaller than the dynamic choice, and it can be forced with the Z_FIXED strategy, which the tests use as a size reference. Many real streams mix stored, fixed and dynamic blocks, so a decoder must accept all three. The trade-off is simple code against a size that is only as good as the guess built into the table.

## Explain it back

Why is the Huffman code reversed when written, while the extra bits are not? Why do length 258 and length 257 use different codes even though they are one apart? When would a fixed block beat a dynamic block in real data?
