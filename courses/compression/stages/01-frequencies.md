## What you are building

A compressor works by noticing which pieces of a file are common and which are rare. The first step is to measure this. In this stage you write a small program that reads any file and prints how many times each byte value appears.

Everything later in the course starts from these counts.

## The idea

### Bytes, not letters

A computer file is a row of **bytes**. A byte is a whole number from 0 to 255. A text file is a row of bytes too: the letter `a` is stored as the number 97, `b` as 98, and a new line as 10. The table that links numbers to letters is called an encoding.

Not every character is one byte. The letter `é` takes two bytes in the common UTF-8 encoding (195 and 169). Your program must not care about letters at all. It counts byte values, whatever the file holds: text, a picture, a program.

So you must open the file in **binary mode**. In Python, `open(path, "rb")` does this, and `.read()` then gives you a `bytes` object. When you loop over a `bytes` object you get one whole number from 0 to 255 per step. In text mode Python would change line endings and could crash on bytes that are not valid text.

### Reading the command line

Your program is started like this:

```
python main.py freq myfile.txt
```

Python puts the words after `python` into a list called `sys.argv`. Item 0 is the script name `main.py`, item 1 is `freq`, item 2 is `myfile.txt`. The starter code already splits these for you. Your job is the function that receives the path.

### Counting

You need a way to keep one count per byte value. Pick what feels natural: a list with 256 slots, or a dictionary from byte value to count. Either works. Think about which one makes it easy to print the values in increasing order, and what happens to a byte value that never appears.

## Your task

Fill in `freq` so that

```
python main.py freq IN
```

reads the file `IN` as raw bytes and prints one line for each byte value that appears in it. Each line is the byte value, a single space, and its count. The lines go in increasing byte order. Byte values that do not appear are not printed.

A worked example by hand. The file holds the three characters `aab`. The letter `a` is 97 and `b` is 98. Two a's, one b, so the output is exactly:

```
97 2
98 1
```

A second one, `abracadabra` (11 bytes): a appears 5 times, b twice, r twice, c once, d once. Sorted by byte value (97, 98, 99, 100, 114):

```
97 5
98 2
99 1
100 1
114 2
```

Check that your counts add up to the file size: 5 + 2 + 1 + 1 + 2 = 11. This is a good habit. If the total is not the file size, you lost or invented a byte.

Edge cases:

- An empty file prints nothing and still exits with code 0.
- A file with only one byte value prints one line.
- A line ending written by Windows is two bytes, `13 10`, and both are counted. Nothing is hidden or changed.

## How it is tested

The test creates files of many kinds and runs your program on each: a three byte file, an empty file, a file with just the byte 0, a file with just the byte 255, a long run of one value, a file holding every value from 0 to 255, text with Windows line endings, English-like text, random bytes and a file of about 100 KB. For each one it counts the bytes itself and compares your output line by line with the expected lines. It ignores a stray carriage return or spaces at the end of a line. It does not accept missing lines, extra lines, wrong counts, or the right lines in the wrong order. Your program must finish in 10 seconds.

## Common mistakes

- Starting the count from the first byte, for example by reading it before the loop. An empty file then crashes the program.
- Stopping the loop one step early, so the last byte is never counted. Check that the total of your counts equals the file size.
- Printing the bytes in the order they first appear in the file. The output must be in increasing byte order.
- Opening the file in text mode. On Windows this turns `13 10` into `10` and the counts are wrong.
- Printing the letter instead of its number, or printing a count of 0 for bytes that do not appear.

## How real tools do it

Real compressors also count symbols, but they count for each block of input, not once for the whole file. zlib gathers the counts while it searches for repeats, then builds new Huffman codes for each block. A flat array of 256 counters is the usual choice, because it is small and quick to update.

## Explain it back

In your own words: why does the program count byte values instead of letters, and what would go wrong for a file that is not text if it counted letters? Why might a compressor count per block instead of once for the whole file?
