## The situation

The company from stage 6 also makes a backup every night. It is one long file of 8 GB in which all kinds of data stand one after the other: tables, texts, pictures, programs. Seven backups are kept.

**The core.** One core has 9 hours for it, from ten at night to seven in the morning. At 20 million steps a second, that is **80 steps** for each byte. The search of stage 6 is part of it.

**The disk.** Seven backups are 56 GB, and the disk for them has 42 GB. So the compressed stream may be at most **75 percent** of the original.

## The idea

The fixed codes of stage 7 are a guess about what files look like. A **dynamic block** has codes that fit its own data. The decoder does not know them, so the block starts with a **header** that holds the code lengths. From the lengths, the decoder rebuilds the codes as you did in stage 4.

A stream may have any number of blocks, and each brings its own codes. That is worth something when the data changes. A code gives short bit strings to common symbols. But what is common in a text is rare in a picture. One code for both fits neither.

A new block is not free either: its header takes space before the first symbol of data. A match may still copy from an earlier block, so a cut costs nothing else.

## The decision

Where does one block end and the next one begin? These designs all work:

- **After a fixed number of tokens.** One number to choose, and nothing to compute. The cuts fall wherever they fall, also in the middle of one kind of data.
- **Where the mixture changes.** Read the tokens in pieces and count roughly which kinds of symbols each one has. When a piece looks very different from the block so far, end the block. You must decide what "very different" means.
- **Where an estimate says so.** From the counts alone, estimate the bits for the block and the next piece together, and for each on its own. Cut when the difference is larger than a header.

**Shortcuts that fail:** the whole file in one block, a new block after 256 tokens or after 16,384, and building the real codes with and without a cut at every place where one could be.

## The floor

The material here is information. The test files are random bytes, but each part of a file uses only 32 of the 256 values, all equally often. To say which of 32 equal values a byte has, you need 5 bits, and no program of any kind can do with fewer. Work out the floor for a file of 50,000 such bytes.

Now the two ways to lose:

- The parts of the first file take turns with eight different sets of 32 values. One block for all of them sees every value equally often. How many bits does its code need for a byte?
- Your header has to give a length to each of the 32 symbols in use. Print the size of one of your headers, and work out what share of the output it is when a block holds 256 tokens, 1,000 and 10,000.

For the steps no floor can be proved, as in stage 6. Write down the floor for the size, and your prediction for both files.

## The limits

| Cost | Limit | Who needs it |
|---|---|---|
| Size of the stream | 75 percent of the file | the disk, which must hold seven backups |
| Steps for each byte | 80 | the core, which must be done by seven o'clock |

**Question the requirement.** The first limit comes from the word "seven". If only what changed since yesterday were stored, what would be left of both limits?

## Your task

```
python main.py deflate IN OUT
```

Write a raw DEFLATE stream of one or more dynamic blocks. Only the last one has `BFINAL` 1. An empty file is one dynamic block without tokens. Each block holds, in this order:

1. `BFINAL` (1 bit) and `BTYPE` 10 (the number 2, lowest bit first).
2. `HLIT` (5 bits): how many literal/length code lengths follow, minus 257. At least 257 are sent, so that symbol 256 is covered.
3. `HDIST` (5 bits): how many distance code lengths follow, minus 1.
4. `HCLEN` (4 bits): how many lengths of the **code length code** follow, minus 4.
5. Those lengths, 3 bits each, in the order that RFC 1951 gives in section 3.2.7. Copy it with care. Zeros at the end can be left out.
6. The literal/length code lengths and then the distance code lengths, as one list, written with the code length code. Its symbols 0 to 15 are plain lengths. 16 repeats the previous length 3 to 6 times (2 extra bits), 17 repeats zero 3 to 10 times (3 extra bits), and 18 repeats zero 11 to 138 times (7 extra bits).
7. The tokens of this block with its codes, then symbol 256.

Build the codes with your stage 8 function: MAX 15 for the two alphabets, MAX 7 for the code length code. Count each literal, each length code and each distance code of the block, and count 256 once.

A code with only one symbol is not complete, and zlib refuses a code length code of that kind. The simple way out: if fewer than two symbols are in use, give unused ones a count of 1 until there are two. This also covers a block with no matches, which must send at least one distance length.

First write every length plainly, with one block for the file. When zlib reads that, add the repeats, and then the cuts. For the empty file, a correct stream is `05 c1 81 00 00 00 00 00 10 ff d5 08`. Yours may differ if you gave the count of 1 to other symbols.

## How it is tested

zlib decodes your stream for 18 files, from an empty one to 100 KB of text. Each stream must be complete and give back the file, and every block must have type 10. It may be at most twice as large as zlib's own, plus 64 bytes.

Then two files are measured. The first has ten unlike parts of 4,000 to 8,000 bytes. The second is 50,000 bytes that are all alike. The steps are those of the whole command, with the search.

Real backups are not random: their parts differ less sharply, and they have more matches. The test cannot tell you how small your own backup would become.

## Measure it, then break it

Run the tests and compare the four numbers with your prediction. Then change the rule for the cuts, not only its number, and run again. The record needs the costs of both.

**Delete.** Write the headers without the symbols 16, 17 and 18 and measure again. How much do the repeats save for a block of your size, and how much would they save in a block ten times larger?

**Break it.** Make your blocks smaller step by step, and then larger, until a limit stops you. Which of the two files stops you in each direction? Then describe a file for which your rule cuts at the worst places.

## How real systems decide

- **zlib** ends a block when its buffer for symbols is full, which is 16,384 entries by default ([deflate.c](https://github.com/madler/zlib/blob/master/deflate.c), `lit_bufsize`). That number also fixes how much memory it needs, which the test here does not count.
- **Go** ends a block after at most 32,768 tokens. The comment beside that number names both sides: smaller sizes give "less optimal blocks", and bigger ones "can make context switching slow" ([deflate.go](https://github.com/golang/go/blob/master/src/compress/flate/deflate.go), `maxFlateBlockTokens`).
- **libdeflate** sorts symbols into ten groups and compares the mixture after every 512 of them. Trying every possible split would be best, its author writes, but "far too slow" ([deflate_compress.c](https://github.com/ebiggers/libdeflate/blob/master/lib/deflate_compress.c), "Block splitting algorithm").
- **Zopfli** has the time. It estimates the cost of many possible splits and searches for the cheapest one ([blocksplitter.c](https://github.com/google/zopfli/blob/master/src/zopfli/blocksplitter.c)).

## Common mistakes

- `HLIT` or `HDIST` off by one, which shifts everything after it.
- Not counting symbol 256 in each block, so that the block cannot end.
- Writing the lengths of the code length code in the order 0 to 18.
- Setting `BFINAL` on every block, or on none when the last cut falls at the end of the file.
- Starting a new byte after each block. The next block begins at the very next bit.

## Explain it back

1. How many times the floor did your two designs cost on each file? How much of that is headers, and how much is codes that do not fit?
2. Why does one block do so well on the second file and so badly on the first?
3. Why are the code lengths sent, and not the codes?
4. The backup becomes 100 times smaller, and there are three days to compress it. Which design do you want now?
