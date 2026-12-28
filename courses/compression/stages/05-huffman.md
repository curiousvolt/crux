## What you are building

You now have the four parts of a compressor: counting bytes, choosing code lengths, packing bits and turning lengths into codes. In this stage you join them. Your program compresses a whole file into a smaller one, and a second command restores the original.

This is not yet a gzip file. The layout is your own. But it is a true compressor, and the later stages swap its pieces for the DEFLATE ones.

## The idea

### Encoding

1. Count the bytes and find the code length for each (stages 1 and 2).
2. Build the codes from the lengths (stage 4).
3. Write a **header**: the information the decoder needs.
4. For each byte of the input, write its code. Pack all the bits into bytes (stage 3).

The order in which the bits of one code are written is up to you in this stage, as long as the decoder reads them the same way. The natural choice is to write the leftmost bit of the code first, because the decoder will then meet the bits in the same order that the code is read. DEFLATE does it this way too.

### Decoding

The decoder reads the header and builds the same codes. It then reads bits one at a time. After each bit it asks: do the bits so far form a complete code? If yes, that is a byte of the output, and it starts again. Because no code is the start of another (the prefix property from stage 2), there is never a doubt. A dictionary keyed by both the length and the value of the code works. Remember that `01` and `1` are different codes.

### What a header must say

The decoder starts with nothing but the file. Think about everything it must know, and write each item into the header.

1. **How to rebuild the codes.** The encoder and decoder must use the same codes. Stage 4 showed that the lengths alone are enough, so the header can hold the length of each byte value. A byte that never appears has length 0. One byte per value, for all 256 values, costs 256 bytes. That is allowed.
2. **When to stop.** The last byte of the file holds filler bits after the real data. A filler of zeros might look like a valid code, and the decoder would print extra bytes. So the header must also say how many bytes the original file had, or the decoder needs some other way to know the end. Think about how many bytes you need for the size of a file up to 100 KB, and how you will write a number into bytes. The Python method `int.to_bytes` and its partner `int.from_bytes` do this. Do not use only 1 byte for the size.

### The size limit

The test allows the output to be at most the bits of the best possible Huffman coding, rounded up to whole bytes, plus 1300 bytes. The 1300 is for your header. A header with a 4 byte size and 256 length bytes uses 260, well under the limit. A header that writes numbers as long text, or a dictionary in text form, may be too big. The limit exists so the header stays honest, not to force clever tricks.

Be aware that for a small file, the output is bigger than the input. A file with 11 bytes becomes about 263. That is normal. The header costs the same however small the file is. Compression only pays off on larger files.

## Your task

Add two commands.

```
python main.py huff-encode IN OUT
python main.py huff-decode IN OUT
```

`huff-encode` reads any file `IN` and writes the compressed form to `OUT`. `huff-decode` reads a file made by `huff-encode` and writes the original bytes to `OUT`. You design the layout. Reuse your earlier code by calling the functions you already wrote. You can keep everything in `main.py`, or split it into more files in the same folder and import them.

A worked example for `aaabbc`. The lengths are a = 1, b = 2, c = 2. By the stage 4 rules the codes are a = `0`, b = `10`, c = `11`. The data bits for a a a b b c are `000` `10` `10` `11`, which is `000101011`, 9 bits. Packed with the first bit in the lowest place, the first 8 bits `00010101` become the byte 168, and the last bit `1` becomes the byte 1. Work out the two data bytes yourself, put the header in front of them, and compare with your encoded file.

Edge cases:

- An empty file must encode and decode back to an empty file. Your header must handle a file with no bytes, where there are no lengths at all.
- A file with one distinct byte, repeated many times, has one code of length 1. Each repeat is 1 bit.
- A file of exactly 256 bytes or 255 bytes tests the size field.
- Files with all 256 byte values, and files with very uneven counts, give long codes. Do not store a length in less than a full byte.
- Both commands must finish within 10 seconds for 100 KB.

## How it is tested

For each of 14 files the test first runs `huff-encode` and checks the size of the result against the limit above. It does not check what is inside. Then it runs `huff-decode` on that output, and compares the result with the original byte for byte. The files include `abracadabra`, an empty file, one byte, one value repeated, two values, every value once, files of 255 and 256 bytes, text, random bytes, a file with a very deep Huffman tree, text with zero bytes and line breaks, and a file of about 100 KB. It shows the first position where the files differ.

## Common mistakes

- Losing the last bits because the last partial byte is not written out.
- Storing the original size in one byte, so any file of 256 bytes or more comes back with the wrong length.
- Not storing the size, so the decoder prints extra bytes taken from the filler bits at the end.
- Treating the codes as numbers and losing their leading zeros, so `01` and `1` get mixed up.
- Failing on the empty file, or on a file with one distinct byte, because a code of length 0 or no code at all was assumed.
- Reading the file in text mode.
- Using the dictionary or tree directly as text in the header, which blows the size limit.

## How real tools do it

A real format must store enough to rebuild the codes, and the size of that storage matters most for small files. zlib checks, for each block, whether the stored, fixed or dynamic layout is the smallest, so a tiny input is never made bigger than it needs to be. Your fixed header of 260 bytes is simple, but it is a poor deal for small inputs. DEFLATE solves this by sending the code lengths in a compressed form, which stage 9 builds.

## Explain it back

What does the decoder need to know that it cannot work out from the packed bits alone, and where in your file did you put it? How would your header change if the file were only 20 bytes long?
