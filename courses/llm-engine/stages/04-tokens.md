## What you are building

Stage 3 cut text into pieces. This stage turns the pieces into **token ids**, the whole numbers the model actually reads, and back. You add two commands:

```
llm.exe tokenize MODEL     text on stdin  ->  ids on one line, separated by spaces
llm.exe detokenize MODEL   ids on stdin   ->  the raw bytes of the text
```

For `Hello, world!` the ids are `9707 11 1879 0`. For `<|im_start|>user\nHi<|im_end|>` they are `151644 872 198 13048 151645`: the chat markers become single tokens, the rest is ordinary text.

The test runs the real `llama-tokenize` program from llama.cpp on the same model file and requires exactly the same ids, on fixed texts and on random ones. All the knowledge you need is inside the GGUF file from stage 1: the token list, the merge list and the token types.

## The idea

### Tokens and the vocabulary

The model has a **vocabulary** of 151 936 entries. Entry number `id` is a short string, and that string is the token. In this file `tokenizer.ggml.tokens` is an array of 151 936 strings, and the id is the position in the array. Common words are one token, rare words are several, and any text at all can be written, because the vocabulary also holds every single byte.

### Byte-level BPE

**Byte pair encoding** (BPE) was first a data compression method. It is used to learn a vocabulary: start with single characters, and repeatedly join the pair that occurs most often into a new token. The result is a list of **merges**, in the order they were learned. Early merges are the most common pairs. **Byte-level** means the characters at the start are the 256 possible bytes of the UTF-8 text. So there is never an unknown character.

To tokenize a piece of text (one of your stage 3 pieces), you replay the merges:

1. Write the piece as a list of single-byte parts.
2. Look at every pair of neighbouring parts. If a pair is in the merge list, it has a **rank**, its position in the list (0 is the most common). Take the pair with the **lowest rank**. Ranks are unique, so two different pairs never share one.
3. Replace that pair by one joined part.
4. Repeat from 2 until no pair is in the list.
5. Each remaining part is a string in the vocabulary. Its id is the token.

A made-up example. Suppose the merges are `h e` (rank 1), `l l` (2), `he ll` (3), `hell o` (4), and the piece is `hello`:

```
h e l l o      pairs: h+e rank 1, l+l rank 2        -> merge h e
he l l o       pairs: l+l rank 2                    -> merge l l
he ll o        pairs: he+ll rank 3                  -> merge he ll
hell o         pairs: hell+o rank 4                 -> merge
hello          no pairs left. One token.
```

Rank is the whole point: a pair of lower rank is always joined first, even if a higher-ranked pair is further left. Do not just take the first pair you find.

In the real file there are 151 387 merges. The first few are `Ġ Ġ`, `ĠĠ ĠĠ`, `i n`, `Ġ t`. The merge `o r` has rank 13, `Ġ w` has rank 33, and `Ġw orld` has rank 1623, which creates the token `Ġworld` (id 1879). The file stores each merge as one string `"A B"` with a space between the two parts.

### The strange characters

You saw `Ġ` above. The vocabulary stores tokens as visible text, but bytes such as a space or a newline are not visible. GPT-2 solved that with a fixed table, **byte to character**, which the Qwen tokenizer also uses:

- The 188 bytes that are printable already (`!` to `~`, `0xA1` to `0xAC`, `0xAE` to `0xFF`) map to the character with the same number.
- The other 68 bytes (`0x00` to `0x20`, `0x7F` to `0xA0`, and `0xAD`) map, in order of byte value, to the characters 256, 257, 258, and so on.

So the space, byte `0x20`, is the 33rd byte of the second group. It becomes character 256 + 32 = `U+0120`, which looks like `Ġ`. The newline `0x0A` becomes `U+010A`, `Ċ`. The text `é` has the bytes `C3 A9`, both in the first group, and becomes the two characters `Ã©`.

The table is used in both directions. When encoding, each byte of a piece becomes its character before any merge, because the merges and the vocabulary are written in characters. When decoding, each character of a token becomes its byte again.

Token 1879, `Ġworld`, therefore means the bytes ` world`, with a space.

### Special tokens

Some tokens are not made by merging. The file gives each token a **type** in `tokenizer.ggml.token_type`: 1 normal, 3 control, 4 user-defined, 5 unused. Here 151 643 are type 1, 267 type 5, 20 type 3 and 6 type 4. The chat tokens are control tokens: `<|im_start|>` is 151644, `<|im_end|>` is 151645, `<|endoftext|>` is 151643. `<think>` (151667) and `</think>` are type 4.

When the text contains the exact string of a type 3 or type 4 token, it must become that one token, not be cut into `<`, `|`, `im` and so on. So `tokenize` first scans the text for special tokens. The text between them is tokenized normally (cut in pieces by stage 3, then merged), and each special token adds its id. Try the longest candidate first at each position. Texts such as `<|im_start` or `<|im_end|` (no closing `>`) are not special tokens and are ordinary text. All the special strings start with `<`, which makes the scan cheap.

The model file also says `tokenizer.ggml.add_bos_token` is `false`, so nothing is added at the start.

### Detokenizing

Each id gives a string. A type 1 token is turned back into bytes with the reverse table. A special token is written as its own text. Write the bytes with no change, in binary mode: they need not be valid UTF-8. A token can hold half of a character (an emoji or a rare character is several bytes, and the merges may not join them all), so the next token continues it.

### Speed

A linear search through all 151 387 merges for every pair is far too slow. Use hash maps: one from pairs to their rank, and one from strings to token ids. Pieces are short, so repeating the pair search after each merge is fine.

## Your task

1. Extend your stage 1 reader to keep the contents of the string arrays `tokenizer.ggml.tokens` and `tokenizer.ggml.merges` and the integer array `tokenizer.ggml.token_type`. The `info` output must not change.
2. In `tokenizer.hpp` write a `Tokenizer` class built from the file, with `encode(text)` returning ids and `decode(ids)` returning bytes.
3. Add `tokenize MODEL` and `detokenize MODEL` to `main.cpp`. `tokenize` prints the ids on one line, separated by single spaces, and a newline. The empty text prints an empty line. `detokenize` reads whitespace-separated ids and writes bytes, no added newline.

## How it is tested

The test compiles `main.cpp` and uses the pinned llama.cpp build `llama-tokenize` as the judge. It first runs `llama-tokenize` on the text, then your `tokenize`, and requires the same ids. It uses 14 fixed texts: plain sentences, code with indentation, digits, Chinese and Japanese, accents, emoji, the full chat prompt with `<|im_start|>`, `<think>` and `</think>`, text around `<|endoftext|>`, the half-written markers `<|im_start <|im_end|`, and the empty text. It adds 12 random texts. For each, it also feeds your ids to your `detokenize` and requires the original bytes back.

Last, it gives your `detokenize` 40 random ids plus 151644, 151645 and 151667, and compares the bytes with the vocabulary's own. Random ids can cut a character in half, so both sides are decoded as UTF-8 with replacement characters before comparing.

## Common mistakes

- Taking the first mergeable pair, not the pair of lowest rank.
- Looking for merges in the wrong alphabet: the merge strings use the `Ġ` characters, so convert bytes first.
- Splitting a merge string `"A B"` wrongly. In the file's alphabet a real space never occurs inside a part (it is `Ġ`), so the one plain space is the separator. Split there.
- Mapping all bytes through `U+0000..U+00FF` instead of the GPT-2 table.
- Not finding the special tokens before cutting the text, so `<|im_start|>` becomes five tokens.
- Treating the type 5 tokens or `<think>` wrongly. Use types 3 and 4, exactly. Type 5 (unused) tokens are never produced by `tokenize`; in `detokenize`, map them through the byte table like normal tokens.
- Text-mode output on Windows: `\n` turns into `\r\n` in `detokenize`. The starter sets binary mode.
- Decoding a special token by the byte table, which turns `<|im_end|>` into garbage.

## How real engines do it

Byte-level BPE, the same idea as here, is used by GPT-2 style tokenizers. Tokenizers differ in their pre-tokenizer rules and special tokens. SentencePiece, used by some other model families, treats the text as a stream of characters and marks spaces with a special symbol instead of a byte-to-character table. The trade-off is that a bigger vocabulary gives shorter token sequences, which means less work per text, but a bigger embedding table to read and store.

## Explain it back

Why must BPE merge by lowest rank and not left to right? What is the byte `0x20` turned into, and why can the vocabulary not simply hold a space? How does the tokenizer treat `<|im_start|>` differently from `<|im_start`? Why can a token hold half of a character, and what does that mean for `detokenize`'s output?

A bigger vocabulary means shorter texts but a bigger embedding table. Which of these costs does matter more on a laptop with 6 GB of memory, and why?
