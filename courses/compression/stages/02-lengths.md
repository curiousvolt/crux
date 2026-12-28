## What you are building

The idea behind Huffman coding is simple. If a byte appears very often, give it a short code. If it is rare, a long one may do. The file gets smaller because short codes are used most of the time.

In this stage your program decides how long each byte's code must be. It does not yet make the codes themselves. That comes in stage 4.

## The idea

### Codes of different lengths

Today every byte takes 8 bits. Suppose a file contains only `a`, `b` and `c`, and `a` is very common. We could use these codes: `a` is `0`, `b` is `10`, `c` is `11`. Now `a` costs 1 bit, `b` and `c` cost 2 bits.

There is a catch. The bits are written one after another with no gaps. If `a` is `0` and `b` is `01`, then the bits `01` could be `b` or `a` followed by something. The decoder could not tell. The fix is a **prefix code**: no code may be the start of another code. The three codes above are a prefix code. This is why a short code for one byte uses up room that other codes cannot use.

### Trees

A prefix code can be drawn as a **binary tree**. Start at the top (the root). Each step down is one bit, left for 0 and right for 1. Each byte sits at the end of a branch, called a leaf. The path from the root to the leaf spells the code. The number of steps is the code **length**, also called the depth of the leaf. A byte near the top has a short code.

### What "best" means

Add up, for every byte, its count times its code length. This is the **total cost**: the number of bits the whole file needs. A Huffman code gives the smallest total cost that any prefix code can reach. Read the beginning of RFC 1951 section 3.2.1 for the picture with trees.

For `aaabbc` (a 3 times, b twice, c once) the best lengths are a = 1, b = 2, c = 2. The cost is 3x1 + 2x2 + 1x2 = 9 bits. If you gave all three bytes length 2 the cost would be 12.

### Building the tree: the part for you to find

David Huffman found a simple method that always gives the best tree. It builds the tree from the bottom, using the counts. The Wikipedia page in your reading describes it, in the section Compression. Work out two things: which items are joined at each step, and how the finished tree gives the length of each byte. Try it on paper with `aaabbc` first and check that you reach lengths 1, 2, 2.

### A priority queue

The method keeps asking for the smallest item in a changing collection. A **priority queue** does that. Python has one in the `heapq` module. You put in tuples such as `(count, something)`. Python compares tuples from the left, so the smallest count comes out first. If two counts are equal, Python compares the next item. If that item cannot be compared, the program crashes. The heapq page, in "Priority Queue Implementation Notes", shows a standard way around this.

You can also sort a list again and again instead of using `heapq`. For 256 values it is fast enough.

## Your task

Add the command

```
python main.py lengths IN
```

It reads the file `IN`, counts the bytes (reuse your stage 1 code), and prints `byte length` for each byte that appears, one per line, in increasing byte order.

Example for `aaabbc`:

```
97 1
98 2
99 2
```

For `abracadabra` one correct answer is

```
97 1
98 3
99 3
100 3
114 3
```

Total cost 5x1 + 2x3 + 1x3 + 1x3 + 2x3 = 23 bits. Another answer, `97 1`, `98 3`, `99 4`, `100 4`, `114 2`, costs 5 + 6 + 4 + 4 + 4 = 23 bits as well. Both are accepted. When counts tie, several best answers exist.

Edge cases:

- An empty file prints nothing.
- A file with one distinct byte prints that byte with length 1. A tree with a single leaf has depth 0, but a code of 0 bits cannot be written, so the rule is length 1.

## How it is tested

The test counts the bytes itself and works out the smallest total cost possible. It then checks your output in four steps. Does it have one line for each byte present, in increasing order? Is every length at least 1? Is the code complete, meaning the sum of 2 to the power of minus length over all bytes is exactly 1? Is the total cost equal to the best? It does not compare with one fixed answer. Cases include a tiny file, two byte values, every value once, text, random bytes, counts of 1 2 4 8, counts that grow like Fibonacci numbers (a very deep tree) and a 100 KB file.

## Common mistakes

- Joining the two largest counts instead of the two smallest. The lengths come out valid but too expensive, and sometimes not even a complete code.
- Reading the lengths off the finished tree wrongly, for example by measuring from the leaf instead of from the root, or by giving some bytes of a joined group a different length from the rest. Check each answer by hand with the total cost.
- Giving a single-byte file length 0.
- Crashing when two counts are equal because the heap tries to compare things that cannot be compared.
- Printing in the order of the heap or of the counts instead of byte order.

## How real tools do it

zlib builds its Huffman trees in trees.c with the same idea: it repeatedly joins the two least frequent nodes. Huffman's method gives the lowest total cost of any prefix code for the same counts, so a real encoder gets the smallest output it can for that block. zlib also uses these lengths to choose between a stored, a fixed and a dynamic block, so the total cost is a number that real tools compare, not just a homework answer.

## Explain it back

Why must a byte that appears very often get a code no longer than a byte that appears rarely? Use the total cost in your answer. Why does zlib compare the cost of three block types, and what would a tie between two of them change?
