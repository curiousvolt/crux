## What you are building

In stage 2 you gave common bytes short codes. Plain Huffman has no limit on how long a code gets. DEFLATE does: a code may be at most **15 bits**, and the small code that describes the other codes (stage 9) is limited to **7 bits**. A file whose byte counts grow like 1, 1, 2, 3, 5, 8, 13 and so on makes plain Huffman produce a code about 20 bits long. A stream with such a code is broken.

This stage writes a version of stage 2 with a maximum length. The command reads counts from a text file, so you can test it without the rest. Write the method as a function that takes the counts and MAX and returns the lengths, because stage 9 calls it once for each code it builds.

## The idea

### Complete codes

For a set of code lengths, add up 2 to the power of minus each length. A code of length 1 contributes 1/2, length 2 contributes 1/4, length 3 contributes 1/8. This sum tells you how much of the space of all bit strings your codes use.

- Lengths 1, 2, 3, 3 give 1/2 + 1/4 + 1/8 + 1/8 = 1. The code is **complete**: every bit string starts with exactly one code.
- A sum above 1 is impossible: there are not enough bit strings for that many short codes (the code is **over-subscribed**).
- A sum below 1 wastes space. The code is **incomplete**. A decoder following the canonical rules may meet a bit string that matches nothing, and zlib refuses many such codes with errors like `invalid code lengths set`.

A Huffman tree always makes a complete code. Your capped code must be complete as well, whenever there are 2 or more symbols. A single symbol gets length 1 (that one is the exception, as in stage 2).

### Why you cannot just cut

Take counts 1, 1, 2, 4, 8 for five symbols. Plain Huffman gives lengths 4, 4, 3, 2, 1. Say MAX is 3. Cut the two 4s down to 3: the lengths 3, 3, 3, 2, 1 add to 9/8. That is over-subscribed, so it is not a code. Something else must get longer to pay for it.

A correct answer here is 3, 3, 3, 3, 1. It adds to 1 and costs 3 + 3 + 6 + 12 + 8 = 32 bits, against 30 bits for the plain code (the cost is each count times its length, added up). The capped code costs 2 bits more because of the cap.

You must find a method that always ends complete. Two families of ideas exist, and both are in your reading:

- Build the tree in a way that respects the limit from the start. The **package-merge** algorithm does this and is optimal. It looks strange at first; read the coin collector explanation and work a small case on paper.
- Build the plain code, then repair the lengths until the sum is exactly 1 again. Zlib's `gen_bitlen` in `trees.c` does a version of this.

Either is accepted. When plain Huffman already fits in MAX, you may simply return it. That is a good way to start: it already passes every case where the cap does not bite.

### Package-merge on a small case

Take the counts 1, 1, 2, 4, 8 (symbols A to E) with MAX 3. Plain Huffman gives lengths 4, 4, 3, 2, 1, which is too long. Package-merge builds rows of items, one row per allowed bit, and pairs neighbours to make bigger items. Work the example on paper. At the end, count how often each symbol appears in the cheapest items you took. You should get lengths 3, 3, 3, 3, 1, which add up to exactly 1 and cost 32 bits in total. Plain Huffman costs 30 bits, but it breaks the limit, so the cap costs 2 bits.

## Your task

```
python main.py limit MAX IN
```

`IN` has lines of `symbol count`, each count above 0. Print `symbol length` for each symbol, in increasing symbol order. Symbols are numbers, as in the input.

Rules:

- No length above MAX, none below 1.
- With 2 or more symbols the lengths add to exactly 1 (as shown above).
- With 1 symbol, its length is 1.
- If plain Huffman already fits in MAX, the total cost must be optimal. When it does not fit, any complete code within MAX is accepted, though a cheaper one is better.
- The input never has more than 2 to the power MAX symbols, so a valid answer always exists. With exactly that many symbols every length is MAX.

Example. Input with lines `1 1`, `2 1`, `3 2`, `4 4`, `5 8`:

- `limit 15` prints `1 4`, `2 4`, `3 3`, `4 2`, `5 1`.
- `limit 3` prints `1 3`, `2 3`, `3 3`, `4 3`, `5 1`.

Other cases: four symbols with counts 100, 1, 1, 1 and MAX 2 must print 2 for all four (that is the only complete choice). Two symbols and MAX 1 give both length 1.

Check your own output with `fractions.Fraction`, so the sum is exact and not a rounded float:

```
python -c "from fractions import Fraction as F; print(sum(F(1, 2**l) for l in [3,3,3,3,1]))"
```

## How it is tested

The test gives many count sets and checks four things: every symbol appears once in increasing order; every length is between 1 and MAX; the sum is exactly 1; and, if plain Huffman fits in MAX, the cost equals the best possible. The sets include five symbols with MAX 3, a single symbol, two symbols with MAX 1, eight equal counts with MAX 3, 256 equal counts with MAX 8, Fibonacci counts for 20 symbols with MAX 15, 10, 7 and 5, 19 symbols with MAX 7 (the shape of the small code in stage 9), 286 falling counts with MAX 15, and random sets.

## Common mistakes

- Clamping each long length to MAX and stopping. The sum goes above 1.
- Giving every symbol the same length so the sum is right but the cost is bad. The test notices when plain Huffman would have fit.
- Returning an incomplete code after lengthening only some symbols.
- Using floating point to check the sum and getting rounding wrong.
- Treating a single symbol like the others. It needs length 1, not 0.
- Printing symbols in the order of count, not by symbol number.

## How real tools do it

DEFLATE caps code lengths at 15 bits, and the small code for the code lengths at 7 bits, so the decoder can use fixed-size tables and the header can store each length in a few bits. zlib does not solve the cap exactly. Its gen_bitlen function in trees.c moves overflowing lengths back under the cap and then repairs the sum, which is faster than package-merge but may not give the cheapest code. The trade-off is a little compression against simpler, quicker code.

## Explain it back

Why can capping a length at MAX make the code invalid, even though every length is within the limit? What does a decoder do when the sum is below 1? Why would zlib accept a slightly costlier code in exchange for a faster repair?
