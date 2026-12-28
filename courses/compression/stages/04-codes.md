## What you are building

Stage 2 gave you code lengths. A length alone is not a code. In this stage you turn lengths into the actual bit strings, using one fixed recipe. The recipe is the one DEFLATE (the format inside gzip) uses.

The payoff is large. If the recipe is fixed, a compressed file does not need to store the codes. It only stores the lengths, and the decoder rebuilds exactly the same codes. This is called a **canonical** Huffman code.

## The idea

### Many codes fit the same lengths

Take lengths 1, 2, 3, 3 for four symbols. Several prefix codes have these lengths. `0, 10, 110, 111` is one. `1, 01, 001, 000` is another. If the encoder and decoder pick differently, the file is garbage. So the rule must be exact.

### The rules

The rules from RFC 1951 section 3.2.2 are:

1. Shorter codes come first. In the list of all codes, every code of length 2 comes before every code of length 3, and so on.
2. Among codes of the same length, the codes are consecutive numbers, handed out in increasing symbol order.

Those two rules, together with one more detail about where a new length starts, give exactly one answer. The detail is the heart of this stage. The RFC states it as a short procedure in three steps. Read it, and try it by hand on the example in the RFC (symbols A to H with lengths 3, 3, 3, 3, 3, 2, 4, 4) before you write code. In the RFC's code, `bl_count[n]` is how many symbols have length n, `next_code[n]` is the next code to hand out for length n, and `<< 1` means times 2, which adds a 0 at the end of the code. The page "Canonical Huffman code" on Wikipedia explains it in words, with another example.

### Codes are bit strings, with leading zeros

A code is a pattern of bits, and zeros at the front count. The code `010` of length 3 is not the same as `10` of length 2. When you handle a code as a number in Python, you must remember its length too. To print the number 2 as the 3 bit string `010`, use the format `format(2, "03b")`. The length can be a variable: look at the "Format Specification Mini-Language" part of the Python docs for a way to put it in.

## Your task

Add the command

```
python main.py codes IN
```

`IN` is a text file with lines `symbol length`, for example

```
10 1
11 2
12 3
13 3
```

Print `symbol code` for each symbol with a length above 0, in increasing symbol order, with the code written as a string of `0` and `1` of exactly its length:

```
10 0
11 10
12 110
13 111
```

Check this one by hand with the rules above. The symbol with length 1 comes first and gets the code 0. Next comes the symbol with length 2. Work out for yourself how its code follows from the previous one, and compare with `10`.

A second example with unused symbols. Input `0 0`, `1 2`, `2 0`, `3 2`, `4 1` prints:

```
1 10
3 11
4 0
```

Edge cases:

- A length of 0 means the symbol is unused. It is not printed and takes no code.
- One symbol of length 1 gets the code `0`.
- The symbols in the input need not be consecutive, and the input lines may come in any order of length. The output is always in symbol order.
- Lengths go up to 15 in DEFLATE. The test has a case with lengths 1 to 15.

## How it is tested

The test writes length lists and compares each printed line with the codes of the RFC procedure. It includes the example from RFC 1951, one symbol, two symbols, lengths 1 2 3 3, a list with gaps and zeros, the fixed DEFLATE literal code with 286 symbols, six random complete codes with up to 286 symbols, and one deep code with lengths 1 to 15. It reports the first line that differs. Spaces and carriage returns at the end of a line are ignored.

## Common mistakes

- Printing the bits of each code in reverse. The rule gives the code with its first bit on the left, and that is what you print. (Later, when codes are written into a file, DEFLATE sends them from the left bit first, and this is why stage 3's bit order will matter again.)
- Handing out codes in plain symbol order and ignoring length. Shorter codes must come first.
- Dropping the leading zeros, so `010` is printed as `10`.
- Counting symbols of length 0 as if they used a code.
- Using the wrong starting point for the next length. A common slip is not shifting, or shifting once too often. Test with the RFC example, where a length-2 code is followed by length-3 codes.
- Crashing when the symbol numbers have gaps, or when the input is a single line.

## How real tools do it

Canonical codes are how real formats avoid storing a table of codes. DEFLATE sends only the code lengths, and the decoder rebuilds the same codes with the rule in RFC 1951 section 3.2.2. JPEG's Huffman tables use the same idea, sending counts of codes per length and then the symbols. The price is that the encoder and decoder must follow the rule exactly, so the format is fixed in detail.

## Explain it back

Why can a compressed file store only the lengths and not the codes themselves? What must the encoder and decoder both do for this to work? What does a format gain by fixing the rule, and what does it lose if a later version wants a different one?
