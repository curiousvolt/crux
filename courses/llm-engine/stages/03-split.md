## What you are building

A language model does not read letters. It reads **tokens**: numbers that stand for common pieces of text. Turning text into tokens takes two steps. First the text is cut into rough pieces, such as words and numbers. Then each piece is turned into tokens. This stage is the first step, the **pre-tokenizer**.

You add one command:

```
llm.exe split
```

It reads text from stdin and prints the pieces, one per line, each as the **lowercase hex of its UTF-8 bytes**. Hex keeps spaces, newlines and non-ASCII letters readable on one line each. For `Hello, world!` the output is:

```
48656c6c6f
2c
20776f726c64
21
```

That is `Hello`, `,`, ` world` (with its leading space) and `!`. Your pieces must be exactly the pieces Qwen's own tokenizer makes. The rule that defines them is a **regular expression**, and you will write the same matching by hand, in C++, without a regex library.

## The idea

### Why cut first?

The next stage merges small pieces into bigger tokens. If it were allowed to merge across a word border, a token might hold the end of one word and the start of the next, and the vocabulary would fill with strange combinations. So the text is cut first, and merges never cross a cut. The cuts are not guessed. The model was trained with one fixed rule, and a different rule gives different tokens, so the model reads text it never saw.

Qwen2 and Qwen3 use this pattern. It is a list of seven alternatives, separated by `|`:

```
(?i:'s|'t|'re|'ve|'m|'ll|'d)
[^\r\n\p{L}\p{N}]?\p{L}+
\p{N}
 ?[^\s\p{L}\p{N}]+[\r\n]*
\s*[\r\n]+
\s+(?!\S)
\s+
```

At the current position, you try the alternatives **in order**. The first one that matches gives the next piece. Then you continue after it. Each alternative is greedy: it takes as much as it can.

### Reading the notation

- `\p{L}` is any Unicode letter, `\p{N}` any Unicode number (digits of every script, also `²` and `½`), `\s` any white-space character (space, tab, newline, no-break space, the wide space `U+3000` and more).
- `[^...]` means any one character *not* in the list. `?` means optional, `+` one or more, `*` zero or more.
- `(?i:...)` means case-insensitive.
- `(?!\S)` is a **negative lookahead**: "the next character is not a non-space", checked without consuming it. It is true at the end of the text too.

The file `unicode_class.hpp` is given. `unicode_class(cp)` returns `kLetter`, `kNumber`, `kSpace` or `kOther` for a code point. You decode UTF-8 into code points yourself and use this function.

### The seven alternatives, one by one

**1. Contractions: `(?i:'s|'t|'re|'ve|'m|'ll|'d)`.** An apostrophe followed by `s`, `t`, `m`, `d`, `re`, `ve` or `ll`, in any case. `I'm` is `I` and `'m`. `DON'T` is `DON` and `'T`. The match does not look at what follows: `'sx` starts with the piece `'s`. An apostrophe that matches none of these falls through to the other alternatives.

**2. Letters: `[^\r\n\p{L}\p{N}]?\p{L}+`.** One optional character that is not a newline, letter or number (so a space, a comma, a bracket, a tab), then one or more letters. The optional character is how a word takes its leading space: ` world` is one piece. It is also how punctuation sticks to a word: `Hello,world` gives `Hello` and `,world`, and `(foo` is one piece when no space comes before the `(`. After a space, the space and the `(` form one piece under alternative 4, and `foo` is its own piece. If the character before the letters is a letter, a number or a newline, it cannot be the prefix, so the letters start at the current position.

**3. One digit: `\p{N}`.** Numbers are cut one digit at a time. `12345` is five pieces. A space before a number stays a piece of its own (see alternative 7).

**4. Symbols: ` ?[^\s\p{L}\p{N}]+[\r\n]*`.** An optional *space* (only a plain space this time), then one or more characters that are not white space, letters or numbers, then any newlines directly after. `...` is one piece, ` !` is one piece, and `wow!!!\n\nnext` gives `wow`, `!!!\n\n` and `next`. An emoji is "other", so ` 😀😀` is one piece.

**5. Newlines: `\s*[\r\n]+`.** A run of white space that ends in newlines. The `\s*` is greedy and takes the whole run of white space, then backs off until a `[\r\n]+` can match. In effect the piece ends right after the **last newline** in the white-space run. In `a  \n  b`, the run after `a` is two spaces, a newline and two spaces; the piece is `  \n`.

**6. White space that leaves one behind: `\s+(?!\S)`.** `\s+` takes the whole run, then the lookahead asks whether a non-space follows. If one does, the regex backs off one character, and now the next character is white space, so the lookahead is true. The result: a run of white space followed by something takes all but its **last** character. That last character is left to be the start of the next piece, which is why a word keeps its leading space. In `a   b` (three spaces) you get `a`, then two spaces, then ` b`. If the run reaches the end of the text, the lookahead is true at once and the whole run is one piece. A run of one character followed by a non-space cannot back off (a match needs at least one character), so this alternative fails.

**7. Any white space: `\s+`.** What is left: a single white-space character followed by something that no earlier alternative wanted. In practice, a space before a digit: `no  1` gives `no`, ` `, ` ` and `1`. The first space comes from alternative 6, the second from 7.

### Real examples

These are real outputs of the reference solution. Each piece is shown in brackets.

| Text | Pieces |
|---|---|
| `Hello,world (foo` | `[Hello] [,world] [ (] [foo]` |
| `DON'T you'll` | `[DON] ['T] [ you] ['ll]` |
| `x = 12345` | `[x] [ =] [ ] [1] [2] [3] [4] [5]` |
| `a   b` | `[a] [  ] [ b]` |
| `a  \n  b` | `[a] [  \n] [ ] [ b]` |
| `end   ` (three spaces at the end) | `[end] [   ]` |
| `tab\t\tx` | `[tab] [\t] [\tx]` |

In the third row, ` =` is alternative 4 (a space and a symbol). The space before `1` is alternative 7 because a digit is not a symbol. In the fourth, three spaces and `b`: alternative 6 takes two, then alternative 2 takes ` b`.

### Working with code points

Work on code points, not bytes. Decode the UTF-8 bytes into code points, keep the byte position where each one starts, and cut the original bytes at the end. A byte below `0x80` is one character. A lead byte starting with `110`, `1110` or `11110` starts a longer character, and the bytes after it start with `10`.

Print each piece as two lowercase hex digits per byte, with a newline after each piece.

## Your task

Write `std::vector<std::string> split_pieces(const std::string& text)` in `tokenizer.hpp` (included from `llm.hpp`), and the `split` command in `main.cpp`: read all stdin as bytes, call it, print the hex lines. Empty input prints nothing. Pieces joined together must always give back the whole input.

The stdin is raw bytes. The starter's `main.cpp` already sets Windows binary mode, so bytes such as `\r` and `0x1A` reach you unchanged.

## How it is tested

The test compiles your `main.cpp` and runs `llm.exe split` on 19 fixed texts, such as `Hello, world!`, contractions in two cases, runs of spaces, `\r\n` and blank lines, tabs, `x = 12345 + 3.14`, Chinese, accented letters, emoji, a wide space (`U+3000`), `...!!!???`, a lone `\n`, a lone space and the empty text; then on 25 random texts that mix letters from several scripts, digits, punctuation, emoji, spaces of all kinds and newlines. It compares your lines with the pieces of its own Python splitter, which was checked once against the Hugging Face `tokenizers` library on 20 000 random texts. The first wrong piece is shown, decoded as text.

## Common mistakes

- Trying the alternatives in the wrong order. The order is part of the rule.
- Treating `\s+(?!\S)` as "all the white space". It leaves the last character for the next piece, unless the run is at the end of the text.
- Letting alternative 2's prefix be a newline or a digit.
- Making alternative 4's prefix any white space. It is only a plain space.
- Cutting `\r\n` apart, or forgetting that alternative 4 takes newlines that directly follow a symbol run.
- Cutting numbers into groups of three (GPT-4's rule). Qwen cuts one digit at a time.
- Forgetting that the contraction match is case-insensitive.
- Working on bytes instead of code points. `é` is two bytes but one letter, and a bad cut gives different pieces.

## How real engines do it

Real pre-tokenizers are written as regular expressions, because the rule is short to state and easy to change. GPT-style splitters differ in small ways: GPT-4 groups digits in threes, while Qwen cuts single digits, and the same text then gets different tokens. A different splitter gives different tokens for the same text, and the model was trained on one specific splitter, so the choice comes from the model, not from the engine.

## Explain it back

Why does the regex have seven alternatives in a fixed order, instead of one rule? For `a   b` with three spaces, which alternative makes each piece, and why does the last space go with `b`? Why does `Hello,world` give `,world` as a piece? What happens to white space at the very end of the text, and what does `(?!\S)` have to do with it?

Why does a model need the same pre-tokenizer it was trained with? What would change in the tokens if a splitter cut digits in threes?
