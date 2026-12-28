## What you are building

So far you only wrote streams. Now you read them. **Inflate** is the reverse of deflate: it takes a raw DEFLATE stream and gives back the original bytes. It must handle all three block types, any number of blocks, and streams made by zlib, whose choices are not yours. It must also refuse data that is cut short or breaks a rule, by stopping with an error and a nonzero exit code.

## The idea

The loop, from RFC 1951 section 3.2.3, is short:

1. Read `BFINAL` (1 bit) and `BTYPE` (2 bits, lowest bit first).
2. Do the block, according to its type.
3. Stop after a block with `BFINAL` set.

Keep one growing output for the whole stream, because a match in a later block may copy from an earlier block.

### Stored blocks (BTYPE 00)

Drop the rest of the current byte: the stored block starts on a byte boundary. Then read `LEN` (2 bytes) and `NLEN` (2 bytes), both with the **low byte first**, and then `LEN` raw bytes. `NLEN` must be `LEN` with all 16 bits flipped; if not, the data is invalid. A stored block of length 0 is valid; zlib writes one to mark a boundary.

### Fixed and dynamic blocks

Both use the same loop. Decode a literal/length symbol:

- Under 256: output that byte.
- 256: the block is over.
- 257 to 285: a length. Read its extra bits, decode a distance symbol with the distance code, read its extra bits, then copy.
- 286 and 287 are never valid. Distance symbols 30 and 31 are never valid.

**Copy one byte at a time**, always from `distance` bytes behind the end of the output as it is now. When the distance is smaller than the length, you copy bytes you wrote moments ago. A single slice copy gets this wrong.

Fixed blocks use the lengths from stage 7, and the fixed distance code has **32** symbols of length 5, because RFC 1951 section 3.2.6 gives distance codes 0 to 31 as 5-bit codes. Symbols 30 and 31 exist in the code but are an error if one is ever read. Some decoders build this table from 30 symbols (the puff.c decoder does), but zlib's inflate builds it from 32 entries, and inftrees.c rejects an incomplete set of lengths for distances, so a 30-symbol table would be incomplete and fail that check. Dynamic blocks read three counts and the lengths of the code length code, then the long list of code lengths with repeats 16, 17 and 18 (the reverse of stage 9). Remember the repeat code 16 repeats the last length that was read, and that a repeat may cross from the first list into the second.

### Decoding Huffman codes

Build the code from lengths exactly as in stage 4. To decode, read one bit at a time and put each new bit at the **bottom** of the code so far, so the first bit read ends up as the highest bit. How will you know when the bits read so far form a complete code, and what should happen if none ever does? A correct decoder handles 100 KB in well under a second.

Other things to look up in RFC 1951 and in `puff.c`, a short readable decoder by the author of zlib, listed under Reading:

- What to do when the lengths over-subscribe (sum above 1): it is an error. A code of exactly one symbol with length 1 is allowed in a dynamic block, for a distance code that is used once. A block with no matches may also send a single distance length of 0, so its distance code is empty. That is valid as long as no distance is ever read.
- That a dynamic block must give symbol 256 a length.

### Errors

These must all end in a nonzero exit code: running out of bytes at any point, even inside a code or a stored block; `BTYPE` 3; a wrong `NLEN`; symbol 286, 287, 30 or 31; a distance larger than the output so far; lengths that cannot form a code. In Python, raise an error, catch it in the main function, print a message to the error stream and exit with 1.

The most common bug: treating the end of the data as the end of the stream and returning what you have. The stream is only complete after the block with `BFINAL`.

## Your task

```
python main.py inflate IN OUT
```

Hand check with bytes the test also uses:

- `01 05 00 fa ff` then `Hello` is one stored block. It gives `Hello`.
- `03 00` is a fixed block with only the end of block. It gives an empty file; `OUT` still must be created.
- `01 05 00 fa ff` then `Hel` is cut short: exit code nonzero.
- `01 05 00 00 00` then `Hello` has a wrong `NLEN`: nonzero.
- `07 00` has `BTYPE` 3: nonzero.

Also stage 11 needs the position where the stream ended, so have your decoding function return the index of the first byte after the last block. If your bit reader loads bytes ahead of time, count only the bytes whose bits you really used.

### A sensible order

1. The bit reader, which fails if you ask for a bit past the end.
2. Stored blocks. Test with the bytes above.
3. Fixed blocks with literals only, then matches. Your stage 7 output is test material. So is `zlib.compress(data, wbits=-15)` from a separate script.
4. Dynamic blocks. Your stage 9 output is test material, and so are streams made by zlib with different levels.
5. The error cases.

## How it is tested

Four groups. Tiny streams built by hand: a stored block, an empty fixed block, a fixed block with an overlapping copy, a copy of 258 bytes from distance 1, four blocks in a row of mixed types, and a copy from exactly 32768 back. Then streams made by zlib at several levels and strategies: empty, stored, fixed, dynamic with deep codes, many small blocks, a second block copying from the first, and 100 KB. Then invalid streams, each of which must give a nonzero exit code: an empty file, a stored block cut short, a wrong `NLEN`, `BTYPE` 3, a copy before the start of the output, unused codes 286 and 30. Last, valid streams cut a few bytes short; the test only keeps cuts that zlib itself rejects.

## Common mistakes

- No byte alignment before a stored block.
- Reading `LEN` high byte first, or not checking `NLEN`.
- Slice copying matches, which shortens overlapping ones.
- Treating running out of data as success.
- Reading Huffman bits in the wrong order.
- Ignoring that code length repeat 16 uses the previous length.

## How real tools do it

zlib's inflate reads Huffman codes through a root lookup table built by inftrees.c, with smaller sub-tables for longer codes, so one lookup can decode several bits at once. zlib also rejects code lengths that are over-subscribed, and most incomplete sets, before it builds the table (inftrees.c). This stage decodes one bit at a time, which is slower but easier to check against the rules. The checks matter because the input may be damaged or made on purpose, and a bad length or distance must stop the decoder with an error rather than read past the end of the buffer.

## Explain it back

Why must an overlapping copy be done one byte at a time? What does your program do when the data ends in the middle of a Huffman code? Why would a fast decoder need more error checks than a slow one?
