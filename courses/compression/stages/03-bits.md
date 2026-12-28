## What you are building

Huffman codes have lengths like 1, 3 or 7 bits. A file can only be written in whole bytes of 8 bits. To save space, you must put many short codes side by side inside the same byte. This stage builds the tool for that: a program that packs a row of single bits into bytes, and one that takes them out again.

To keep things easy to test, the bits are written as text. The characters `0` and `1` stand for bits.

## The idea

### Numbers as bits

A byte is 8 bits. Each bit has a place value, from the right: 1, 2, 4, 8, 16, 32, 64, 128. The byte `00000101` has a 1 in the places worth 1 and 4, so it is the number 5. The rightmost bit is the **lowest** bit (also called the least significant bit). The leftmost is the **highest**.

### Which bit comes first

The rule for this course is the one used by DEFLATE: **the first bit goes into the lowest bit of the first byte**, the second bit into the next place, and so on. When a byte is full, the next bit starts a new byte.

The bits `101` become `00000101`, which is the number 5. The first bit is the `1` at place value 1, the second bit `0` is at place value 2, the third bit `1` is at place value 4. The rest of the byte, the unused high bits, is filled with 0.

Ten bits `1000000011`: the first 8 bits `10000000` become `00000001` (the first bit is lowest, so only the place worth 1 is set), which is 1. The last two bits `11` go into a new byte: `00000011`, which is 3. The output is the two bytes 1 and 3.

### Shifting and masking

Python has operators to work on single bits of whole numbers. Read the section "Bitwise Operations on Integer Types" in the docs. You need four ideas:

- **Shift left** `x << n` moves every bit n places to the left. It is the same as multiplying by 2 to the power n. So `1 << 3` is 8.
- **Shift right** `x >> n` moves bits to the right. The lowest bits fall off.
- **AND** `x & y` keeps a bit only if it is 1 in both numbers. Using `& 1` gives you just the lowest bit of a number. Using `& 255` keeps only the lowest 8 bits. A number like this one, used to cut away bits, is called a **mask**.
- **OR** `x | y` sets a bit if it is 1 in either number. It is how you put a bit into a place without disturbing the others.

By hand: the byte 5 is `00000101`. To read the bit at place 2 (counting places from 0 at the right), shift right by 2 to get `00000001` and mask with 1. The answer is 1. The bit at place 1 gives 0.

### Bytes in Python

A `bytes` object is an unchangeable row of numbers from 0 to 255. A `bytearray` is the same but you can add to it with `append`. You write either to a file opened with `"wb"`. Reading a file opened with `"rb"` gives `bytes`, and looping over it gives numbers.

The program receives its arguments as text. In `unpack IN OUT N` the value N arrives as the string `"10"`. Use `int(...)` to turn it into a number.

## Your task

Add two commands.

```
python main.py pack IN OUT
python main.py unpack IN OUT N
```

`pack`: `IN` is a file holding only the characters `0` and `1`, with no line break. Write to `OUT` the packed bytes as described above. If the number of bits is not a multiple of 8, the last byte is partly filled and must still be written, with its unused high bits set to 0.

`unpack`: `IN` is a packed file. Write to `OUT` the first N bits as the characters `0` and `1`, reading each byte from its lowest bit upward. N can be smaller than the number of bits in the file. This matters because the last byte often holds filler bits that are not data.

Examples:

- `pack` of `1` writes one byte, 1.
- `pack` of `101` writes one byte, 5.
- `pack` of `111111111` (nine ones) writes two bytes, 255 and 1.
- `unpack` of the single byte 3 with N = 3 writes `110`.
- `unpack` of the two bytes 1, 3 with N = 10 writes `1000000011`.

Edge cases:

- `pack` of an empty file must still create an output file, with no bytes in it.
- `unpack` with N = 0 writes an empty file.
- Open all files in binary mode, so the output bytes are exactly what you meant.

## How it is tested

The test packs many bit strings: a single 1, a single 0, one bit set at each end of a byte, three bits, nine ones, a long run of ones, random strings with lengths that are and are not multiples of 8, and 100000 random bits. It compares your bytes with the correct ones exactly. Then it runs `unpack` on known bytes and on your own packed forms, with N equal to the full length and with N smaller, and compares the text. A trailing line break in the `unpack` output is ignored.

## Common mistakes

- Putting the first bit in the highest place of the byte. The text `1` then gives 128 instead of 1.
- Writing only the full bytes and losing the last partial byte, for example for `101`.
- Ignoring N in `unpack` and printing every bit of the last byte.
- Forgetting that N comes in as text.
- Building the result with a list of lists or strings that grows with each bit in a slow way. 100000 bits must finish well within 10 seconds, so avoid anything that copies the whole output for each bit.

## How real tools do it

zlib keeps a small bit buffer and writes whole bytes only when enough bits have built up, instead of touching the output for every bit. DEFLATE sends the lowest bit of each number first, which lets a decoder refill its buffer one byte at a time and take bits off the bottom. Huffman codes are the exception: they are sent starting with their top bit, so a decoder reads them one bit at a time from the first bit. The choice is a trade-off between simple, fast buffering and how each kind of value is read.

## Explain it back

Why does `unpack` need N? What would you get back from `pack` then `unpack` if the number of bits was 5 and you ignored N? Why does DEFLATE use two bit orders in the same stream?
