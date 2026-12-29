## The situation

A writer gives a file to the model on their laptop and asks for corrections. The model writes the whole file again with a few changes: 800 tokens, and nearly all of them were in the prompt. The same writer also asks questions, and those answers are fresh text.

- **Memory.** One pass through the model reads all 639 MB of weights, about 30 milliseconds on the laptop of stage 14. One pass for each token keeps the memory busy for 24 seconds. The writer accepts 6. That is 200 passes for 800 tokens, or **25 for 100**.
- **Battery.** Each token that is run costs about 600 million multiplications, needed or not. On fresh text the writer gives at most a fifth on top: **20 tokens for 100**. On a file they get something back for it, and give three times as much: **60**.

## The idea

The model only scores the next token. To write text you take the token with the highest score, add it to the text, run it, and ask again. This is **greedy decoding**.

The cache of stage 8 makes that cheap. A new token runs alone, at the next position, and finds the keys and values of all earlier ones in the cache.

One pass can also run several tokens and use each weight for all of them. But you do not know the next tokens before the model has chosen them. You can **guess** them. Run the last token and your guesses in one pass. The model then says, for each place, what it would have chosen. Guesses that agree are kept, up to the first wrong one, and the rest is thrown away. The text is exactly the same as without guesses. Only the number of passes changes.

Where do guesses come from? From the text itself. If the last few tokens stood somewhere before, the same tokens may follow again.

## The decision

How many tokens must match before you guess, and how many do you guess? These designs all work:

- **A longer match, then a long guess.** Wait until a fixed number of tokens match, then guess as many as you may. You guess rarely, and after every change in the file you wait again.
- **The guess grows with the match.** Start early with a few tokens, and guess more as the match gets longer.
- **Learn from the last guess.** All right: guess more next time. Wrong: guess less. The rule finds out by itself what kind of text it is in, and pays for finding out.

**Shortcuts that fail:** never guessing, guessing ten tokens as soon as two match, and waiting for a match of 24.

## The floor

Two materials: **passes**, because each one reads all the weights, and **tokens run for nothing**, because each one is arithmetic that nobody needed.

One pass may carry 31 guesses. (The work arrays of 32 tokens take about 2 MB, which the cache of a laptop processor can still hold.) If every guess were right, how many tokens would one pass add to the text? How many passes would 100 tokens need?

The floor for wasted tokens is 0, and one design reaches it. Which one, and what does it pay?

In the test, a place in about every 60 tokens of the file is changed. Predict for your rule: how many passes go by after a change before you guess again, and how many guessed tokens lie behind the next change? Write the floor and your prediction in the record before you run the tests.

## The limits

| Cost | Limit | Who needs it |
|---|---|---|
| Passes for 100 tokens, rewriting a file | 25 | the writer, who waits for the memory |
| Tokens run for nothing for 100 written, rewriting a file | 60 | the battery |
| The same, fresh text | 20 | the battery |

**Question the requirement.** The writer could ask for the changed lines only, instead of the whole file. What would that do to both costs, and what would they have to do themselves?

## Your task

Add the command `llm.exe generate MODEL N`, with the prompt on standard input. It prints the ids of at most `N` new tokens on one line.

1. Tokenize the prompt with stage 4, with special tokens and nothing added at the start. Run it through the model. The logits of its last position choose the first token.
2. `<|im_end|>` (151645) and `<|endoftext|>` (151643) end the text. They are not printed and do not count.
3. Your `Model` keeps the cache and its position between calls. A new token runs at the position after the last one, not at 0. Keys are stored after their rotation and are not rotated again.
4. Write the rule in a header that `llm.hpp` includes, in `namespace llm`:

```cpp
class Drafter {
public:
    // text: the prompt and everything written so far.
    // Returns the tokens that you expect next. None is a good answer.
    std::vector<int> guess(const std::vector<int>& text);
    // After the pass: of `guessed` tokens, the first `right` were right.
    void result(int guessed, int right);
};
```

5. In each pass, run the last chosen token and the guesses, but never more than 31 of them, and never more than still fit in `N`. Row `k` of the logits chooses the token after the `k`-th token of the pass. It counts only if every guess before it was right.
6. Then remove the rows of the wrong guesses from the cache, and call `result`.
7. `--guess 0` switches the guesses off. The ids must be the same with and without them.

Let `logits`, `generate` and later `chat` use one `forward` function. If your `forward` runs the tokens of a pass one after the other, that is right too. The guesses then bring no speed yet: stage 14 changes that.

## How it is tested

**Against your own `logits`.** For 4 of 8 prompts, `generate MODEL 32` must choose what `logits` puts first for the whole text at once, unless its top two are within 0.3.

**Against llama.cpp.** Two correct engines add numbers in a different order, and llama.cpp and you may store the cache differently. When two tokens are almost equally likely, that can turn the choice around, and the texts part. So the test looks at the gap between llama.cpp's two best log-probabilities. Where it is 0.6 or more, your choice must be the same.

**The cache.** After a prompt of about 84 tokens, with `--guess 0`, 25 tokens may take at most 6 times as long as 1.

**The guesses.** On small models with random weights, the ids with and without guesses must agree. Then your `Drafter` plays through texts that are fixed in advance: a Python file that comes back with changes, five times, and three texts in plain English.

The test counts passes, and does not see that a pass with many tokens takes longer than a pass with one. It cannot see whether `generate` uses your `Drafter`. A real model also repeats itself more, or less, than these texts do.

## Measure it, then break it

Run the tests and compare the numbers with your prediction. Then build a second rule and run again. The record needs the costs of both.

**Delete.** Take the guesses out with `--guess 0` and time a long answer both ways. Do it now and again after stage 14. When do they pay?

**Break it.** Find a text that is worst for your rule: one in which the match is always long enough and the guess is always wrong. How many tokens for nothing do you get for 100 written? Which of your designs has an upper bound?

## How real systems decide

- **Hugging Face Transformers** starts early: its prompt lookup is content with 2 matching tokens, or even 1, and its class guesses 10 by default ([candidate_generator.py](https://github.com/huggingface/transformers/blob/main/src/transformers/generation/candidate_generator.py)).
- **The author of that method** used 3 and 10, and says the values "were chosen on very little testing" ([prompt-lookup-decoding](https://github.com/apoorvumang/prompt-lookup-decoding)).
- **llama.cpp** waits. `ngram-simple` looks for 12 matching tokens and then guesses 48, and `ngram-mod` looks for 24. By default it does not guess at all ([speculative.md](https://github.com/ggml-org/llama.cpp/blob/master/docs/speculative.md)).

The same question has very different answers. The best one depends on what a wrong guess costs on the machine, and on how much the text repeats.

## Common mistakes

- Numbering the tokens of each pass from position 0.
- Leaving the rows of wrong guesses in the cache.
- Accepting a right guess that comes after a wrong one.
- Finding the end of the text as a match for itself.
- Printing the stop token, or going on when it is one of the guesses.
- Running the whole text again for every token. It gives the right ids and fails the time limit.

## Explain it back

1. How many times the floor do your two rules need in passes, and where do the other passes go?
2. Why is the text the same whether the guesses are good or bad?
3. Two matching tokens are enough in a file and not in an answer. Why?
4. Your engine moves to a machine with memory that is ten times as fast. Which limit loses its reason, and how does your rule change?
