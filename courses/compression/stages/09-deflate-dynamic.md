## What you are building

Fixed codes are a guess about what files look like. A **dynamic block** instead uses codes fitted to this file, and stores the code lengths at the start of the block so the decoder can rebuild the same codes (you know how from stage 4). It uses the matches of stage 6, the bit writer, the codes of stage 4 and the length limit of stage 8.

## The idea

### What a dynamic block holds, in order

1. `BFINAL` (1 bit) and `BTYPE` 10 (the number 2, written lowest bit first).
2. `HLIT` (5 bits): number of literal/length code lengths sent, minus 257.
3. `HDIST` (5 bits): number of distance code lengths sent, minus 1.
4. `HCLEN` (4 bits): number of code length code lengths sent, minus 4.
5. That many 3 bit numbers: the lengths of the **code length code**, in a strange fixed order.
6. The code lengths for the literal/length alphabet, then for the distance alphabet, written with the code length code.
7. The data: your tokens with the new codes, then the end of block symbol 256.

The decoder reads the two lists in step 6 as one long run of numbers, so a repeat symbol may start in the first list and end in the second. You may also write each list on its own with no repeat crossing over; both are valid.

### The code length code

The code lengths are themselves compressed with a small Huffman code over 19 symbols:

- 0 to 15: a code length, written as it is.
- 16: repeat the previous length 3 to 6 times (2 extra bits).
- 17: repeat length 0, 3 to 10 times (3 extra bits).
- 18: repeat length 0, 11 to 138 times (7 extra bits).

Each of its lengths is stored in 3 bits, so it cannot be above **7**. Use your stage 8 program with MAX 7. The 19 lengths are stored in the order given in RFC 1951 section 3.2.7, which is not 0 to 18. Copy that order from the RFC with care; it cannot be worked out. Trailing zeros can be left out, which is what `HCLEN` is for.

### The limit of 15, and why to use stage 8

Literal/length and distance code lengths are at most 15. The tests in this course do not force a code longer than 15 bits, so a plain Huffman from stage 2 can pass them. Use stage 8 anyway: plain Huffman gives codes longer than 15 bits when the counts grow like 1, 1, 2, 3, 5, 8 and so on, and DEFLATE cannot store those. So call your stage 8 code with MAX 15 for both alphabets, and MAX 7 for the code length code.

### Counting and the traps

- Count each literal, each length code (not each length) and each distance code from your tokens. Count the end of block symbol 256 once. Forgetting it leaves 256 without a code and you cannot write it.
- Every code in a dynamic block must be complete (stage 8). One symbol alone is a problem: a code with a single symbol of length 1 is incomplete, and zlib rejects an incomplete code length code. The format allows a single 1 bit code for the other two, but not every decoder is as relaxed. The simple solution: if fewer than two symbols are used in an alphabet, give some unused symbols a count of 1 until there are two.
- A file with no matches uses no distance codes at all, but the block must still send at least one distance code length. (`HDIST` 0 means one length is sent, not none.) Two codes of length 1, by the trick above, is the safest. The end of RFC 1951 section 3.2.7 describes the single code and zero code variants.
- `HLIT` is the count minus **257** and `HDIST` the count minus 1. An off-by-one here shifts everything after it.
- An empty file still needs a block: only the end of block symbol. It must be a dynamic block here, not a fixed one.
- You must send at least 257 literal/length lengths so that symbol 256 is covered. Sending all 286 is allowed, or stop after the last length that is not 0.

### Checking a stream by hand

Use `zlib.decompress(open('out.bin','rb').read(), -15)` as in stage 7. For the empty file, a correct stream is 12 bytes: `05 c1 81 00 00 00 00 00 10 ff d5 08`. The first byte `05` is `00000101`: `BFINAL` is 1 and the next two bits (0 then 1) make `BTYPE` 2. Then `HLIT` is 0 (257 lengths), `HDIST` is 1 (2 lengths) and `HCLEN` is 14 (18 lengths). Symbols 0 and 256 get length 1, and so do the two distance codes: a spare symbol was added to each alphabet. Your bytes may differ if you chose another spare, and that is fine.

## Your task

```
python main.py deflate IN OUT
```

Write one block with `BFINAL` 1 and `BTYPE` 10 using the steps above. Output a complete raw DEFLATE stream.

### A sensible order

1. Count symbols and get the lengths from stage 8 for both alphabets. Print them and check each sums to exactly 1.
2. Write the header with every length written plainly (symbols 0 to 15 only, no repeats) and all 19 code length code lengths. This is wasteful but valid. Test on the file `a`.
3. Add trailing-zero trimming for `HLIT`, `HDIST` and `HCLEN`.
4. Add 17 and 18 for runs of zeros, then 16.
5. Try the empty file, equal bytes, text and random bytes.

## How it is tested

The test runs your command on 18 inputs and lets zlib decode each result: it must be complete, with nothing after it, and equal the input. It then reads your block headers and requires every block to be type 10, including for the empty file. It also requires the output to be no more than twice as big as zlib's own best output plus 64 bytes. That needs matches and codes fitted to the data. Inputs include one letter, the empty file, every byte value once, random bytes, a copy 32768 back, very skewed counts, 100000 equal bytes and about 100 KB of text.

## Common mistakes

- Writing the code length code lengths in the order 0 to 18.
- Not counting symbol 256, so the stream cannot end.
- `HLIT` or `HDIST` off by one, such as storing the count minus 256, or the count itself.
- Using fixed codes for the empty file.
- A single symbol of length 1, which makes an incomplete code.
- Using plain Huffman and not the limited version, so a deep code breaks the stream.
- Starting with repeat code 16, which has no previous length to repeat.
- Writing a code length with 3 bits when the value is above 7.

## How real tools do it

Real encoders pick the cheapest of the stored, fixed and dynamic layouts for each block. The dynamic header is itself compressed: the code lengths are coded with a small Huffman code over 19 symbols, using the repeat symbols 16, 17 and 18. zlib does this in its scan_tree and send_tree functions in trees.c. The trade-off is extra work at the start of each block against fewer bits for the data, which pays off only for blocks that are big enough.

## Explain it back

Why must the end of block symbol be counted when you pick the codes? What would a decoder do with a literal/length code that is incomplete? How does zlib decide that a dynamic block is worth its header?
