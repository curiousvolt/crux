## The situation

A server receives compressed data from thousands of devices. Most of it is short messages of about 1,000 bytes, and some of it is long files. Your program must unpack it all. Two parts of the machine set the limits.

**The core.** One core unpacks 1 MB of output a second. At 20 million steps a second, as in stage 6, that is **20 steps** for each byte.

**The memory.** 4,096 streams are open at the same time, and 512 MB are there for them. So one stream may hold at most **128 KB**. The senders choose their own codes. The limit must hold for any codes that DEFLATE allows.

## The idea

Reading a DEFLATE stream is called **inflate**. Most of it is one loop: find the next symbol, then write a byte or copy a match. The codes stand one after another with nothing between them, and each has 1 to 15 bits. You only know how long a code is once you have found it.

The simple way takes one bit, asks whether that is a code, and if not takes the next bit. But nothing stops you from looking further. You can read the next 15 bits as one number without using them up, find out which code they begin with, and then move forward by the length of that code.

A table can answer in one step. Take the next bits as the index of a list, and let the entry hold the symbol and the length. If the list is wider than the code, the bits after the code can be anything, so the same entry stands at many places.

## The decision

What do you build before the first symbol, and how much do you leave for the search? These designs all work:

- **Compare with the end of each length.** By the rules of stage 4, all codes of one length are neighbours. Store where each length ends, look at the next 15 bits, and go through the lengths until they fit. No large table at all.
- **Two levels of tables.** The first is indexed with the next few bits. For a longer code, its entry leads to a small second table for the remaining bits.
- **A table for short codes, a search for the long ones.** One small table, and the comparison above for whatever is not in it.

In the last two you also choose the width of the first table.

**Shortcuts that fail:** testing one bit after the other, one table as wide as the longest code, and filling a table for 15 bits for every block.

## The floor

**Memory.** A match may copy from 32,768 bytes back. So a decoder must keep that much of its output, or all of it when the output is shorter. The test measures memory on a stream with 2,000 bytes of output. That gives the floor.

Now one table for codes of 15 bits. A Python list takes 8 bytes for each entry. How large is it? And a block has two codes.

**Steps.** No floor can be proved, as in stage 6. But you can find the least for a loop that goes bit by bit. The long file has 40,000 bytes and is 31,000 bytes long when compressed. How many bits is that for each byte? Some steps are needed for every byte anyway, to call the search and store the result. Count them in your own loop. How many are then left for each bit?

Write down both, and your prediction for the message and for the file.

## The limits

| Cost | Limit | Who needs it |
|---|---|---|
| Steps for each byte, in a short message and in a long file | 20 | the core, which must keep up with the devices |
| Memory for a stream with the deepest codes | 128 KB | the server, which has 4,096 streams open |

**Question the requirement.** The second limit counts every open stream. How many of them are in the middle of a block at the same moment? What could a stream that waits for data give back?

## Your task

```
python main.py inflate IN OUT
```

1. Read `BFINAL` (1 bit) and `BTYPE` (2 bits, lowest first), decode the block, and stop after the block with `BFINAL` 1. All blocks write to one output, and a match may copy from an earlier block.
2. **Type 00, stored.** Skip the rest of the current byte. Then come `LEN` and `NLEN`, 2 bytes each, low byte first, and `LEN` bytes of data. `NLEN` must be `LEN` with all bits flipped. `LEN` may be 0.
3. **Type 01, fixed.** The codes of stage 7. The distance code has 32 symbols of 5 bits, and 30 and 31 are an error when they are read. So are 286 and 287 in the other code.
4. **Type 10, dynamic.** The header of stage 9 in reverse. A repeat may cross from the first list into the second.
5. **A match** may be longer than its distance. Then it also copies bytes that it has just written.
6. Return the index of the first byte after the stream as well. Stage 11 needs it. If you look ahead, count only the bits that you used.

**Errors** end with a nonzero exit code: data that ends too early, also inside a code; type 11; a wrong `NLEN`; a distance that reaches before the start of the output; bits that are no code; a repeat with nothing before it, or past the end of the lists; no length for symbol 256; and lengths that cannot form a code. The sum from stage 8 must be exactly 1. Two exceptions are valid: a literal or distance code with a single symbol of length 1, and a distance code with no symbols, as long as no distance is read.

```
01 05 00 fa ff 48 65 6c 6c 6f      a stored block: Hello
03 00                              an empty fixed block: OUT is empty
01 05 00 fa ff 48 65 6c            cut short: an error
01 05 00 00 00 48 65 6c 6c 6f      a wrong NLEN: an error
07 00                              type 11: an error
```

## How it is tested

Your program reads small streams made by hand, and streams from zlib with all block types and up to 100 KB. It must refuse broken streams and streams that are cut short. Then the test counts. The steps are measured on a message of 1,000 bytes and a file of 40,000 bytes, both compressed by zlib. The memory is measured on a stream made by hand, in which both codes have the lengths 1, 2, 3 and so on up to 15.

Both counts start when your program opens the file, so what it prepares once when it starts is free. The step count does not see how much a built-in writes: filling a thousand entries with one slice is one step. The memory count does see those entries. It also sees all of your output, which a real server would send on, keeping only the last 32,768 bytes.

## Measure it, then break it

Run the tests and compare the three numbers with your prediction. Then build a really different design and run again. The record needs the costs of both.

**Delete.** A block has at most 30 distance codes and up to 286 of the others. If you use tables, make the one for distances smaller. If you use none, look for a line that runs for every symbol and is needed only for a few. What changes in each of the three numbers?

**Break it.** Make the first table one bit wider, again and again. If your design has none, put one in front of it. Which limit stops you, and at how many bits? Then say which stream a sender would choose to make your program work as hard as possible.

## How real systems decide

- **zlib** uses two levels, with 9 bits first for literals and lengths and 6 for distances. With one table for 15 bits "you end up spending more time filling in duplicate symbol entries than you do actually decoding", its author writes ([algorithm.txt](https://github.com/madler/zlib/blob/master/doc/algorithm.txt), section 2). He also searched for the most entries that any valid code can need: 852 and 592 ([inftrees.h](https://github.com/madler/zlib/blob/master/inftrees.h)).
- **stb_image**, a small image library, has one table of 9 bits. For longer codes it goes through the lengths ([stb_image.h](https://github.com/nothings/stb/blob/master/stb_image.h), `stbi__zhuffman_decode_slowpath`).
- **puff**, also by an author of zlib, goes bit by bit. It is "not written for speed but rather simplicity", and typical data takes it about four times as long as zlib ([puff.c](https://github.com/madler/zlib/blob/master/contrib/puff/puff.c)).

## Common mistakes

- Treating the end of the data as the end of the stream. Only a block with `BFINAL` ends it.
- Looking ahead near the end and not noticing that a code used bits that were never there.
- Using the next bits as an index without turning the code around. The first bit of a Huffman code is its highest.
- Copying a match with one slice, which is too short when the length is larger than the distance.

## Explain it back

1. Give the three costs of both your designs. For which server would the one you rejected be right?
2. Which of your steps are paid once for each block, and which for each symbol?
3. Why is it a problem when the sender decides how much memory your program needs?
4. What does your program do when the data ends in the middle of a code?
