## The situation

Somebody chats with your engine all day long. The laptop has 512 MB for the cache, which is 4,096 tokens. In the afternoon the chat is longer than that, and something has to go.

- **Waiting.** Reading text costs time: about 90 tokens a second on the laptop of stage 14. Somebody who waits longer than 30 seconds for an answer closes the window. So at most **2,700 tokens** may be read before an answer starts.
- **Remembering.** People come back to what was said a few messages ago. At least **1,000 tokens** of the chat must still be there.
- **Explaining.** When an answer looks wrong, a colleague pastes the text that is left into a new chat and wants to see the same answer. Nobody has put a number on this one.

## The idea

For the model, a chat is one long text. Special tokens mark who speaks, and the cache holds the keys and values of all of it. A new message only has to be read itself.

When the cache is full, the oldest turns must be forgotten. But the rows that stay have two marks of the old text on them:

- **Their position.** Each key is rotated for the place it had. If 500 tokens in front of it go, the key can be rotated back by 500. That is cheap.
- **What they saw.** A key was worked out in 28 layers, while the model could look at everything before it. Also at the text that you now forget. Nothing can take that out, except reading the text that stays again, from an empty cache.

## The decision

What do you forget, and what do you do with the rest? These designs all work:

- **Forget much at once, and read the rest again.** Cut down to about half of the window. It is a long wait, but then there is room for a long time.
- **Forget little, and move the rows.** Drop the oldest turns that are in the way, rotate the other keys back, and go on at once.
- **Forget much, and move the rows.** They move less often. Each move rounds the stored keys once more, which the test does not measure.

**Shortcuts that fail:** forgetting only what is in the way and reading the rest again, always keeping the newest 30 turns, and starting again with nothing.

## The floor

The material is **tokens read**. Every new message must be read once, so the longest message is the least that any design can reach for the longest wait.

For what is remembered there is an upper end instead. The window must hold the chat, the new message and room for the longest reply. The test has one chat with messages of up to 30 tokens and room for replies of 64, and one with messages of up to 300 and room for 512. Work out the most that can still be there in both chats.

Now take your rule and the chat with long messages. Predict how many tokens are read in the worst case, and how many are still there in the worst case. Remember that only whole turns can go. Write this in the record before you run the tests.

## The limits

| Cost, with short and with long messages | Limit | Who needs it |
|---|---|---|
| Most tokens read before an answer | 2,700 | the person who waits |
| Fewest tokens of the chat still there | at least 1,000 | the person who refers to it |
| Answers from a cache that has seen forgotten text | none: you decide | the colleague who has to explain an answer |

**Question the requirement.** Must the wait come after the message? Think of the minutes in which nobody types. What could your program do then, and what if the next message comes too early?

## Your task

Add the command `llm.exe chat MODEL N --ctx C`. It reads one message per line and answers each with up to `N` tokens. The cache never holds more than `C` tokens. Without `--ctx`, `C` is 4096.

**The text.** One turn is exactly this, where `\n` is a real newline:

```
<|im_start|>user\nMSG<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\nREPLY<|im_end|>\n
```

The empty `think` block tells Qwen3 to answer at once. The model stops at `<|im_end|>`, so that token has not been run yet. Run `<|im_end|>\n` at the start of the next turn, together with the new message. If the reply was cut off after `N` tokens, run its last token as well, so that the cache holds the whole reply.

**The output.** Three lines for each message, flushed before you read the next one:

```
prefill <number of tokens>
<the ids of the reply>
reply <the text of the reply>
```

`prefill` counts the tokens that were run before the reply began, also those that you read again. In `reply`, write `\`, newline, carriage return and tab as in stage 1.

**The rule**, in a header that `llm.hpp` includes, in `namespace llm`:

```cpp
struct Room {
    int forget;  // how many of the oldest turns to forget
    bool rerun;  // true: read the rest again. false: move its rows
};
Room make_room(const std::vector<int>& turns, int need, int window);
```

`turns` has the number of tokens of each earlier turn, from its `<|im_start|>` to the `\n` at its end. `need` is the new message plus `N`. While everything fits, forget nothing. Your `chat` does what `make_room` says, so build the way that your design uses.

**When you move rows,** every turn begins with the same tokens, `<|im_start|>user\n`. Leave these first rows of the cache where they are and take the forgotten rows out behind them. The text is the same, and the very first rows stay. The model needs those: research has found that it fails when they are gone, even if their words mean nothing.

## How it is tested

One of three short chats runs on the real model. Each `prefill` must count only the new tokens, and the replies are compared with llama.cpp as in stage 11.

Then 24 messages go to a small model with random weights and a window of 400. It has one layer, so there a key depends only on its own token and position. Both ways to forget must then give the same answers as your `logits` for the text that stayed.

For the costs, `make_room` plays two chats in a window of 4,096: 3,000 short turns and 300 long ones. What is still there counts without the new message.

The test cannot see how good the answers are after a move, or whether you kept the first rows.

## Measure it, then break it

Run the tests and compare with your prediction. Then build a design that pays with something else, and run again. The record needs both.

**Delete.** Each turn carries an empty `think` block. Qwen says that the history should hold only the final answers ([model card](https://huggingface.co/Qwen/Qwen3-0.6B), Best Practices). Count what leaving out the earlier blocks would save in 100 short turns. Then say what it would cost, when the cache already holds them.

**Break it.** Chat with the real model in a small window, such as `--ctx 300`, until it has forgotten something three times. Paste the text that is left into a new chat. Does it give the same answer in your two designs?

## How real systems decide

- **llama.cpp** can move the rows. When the window is full it drops half of the tokens after the ones you asked it to keep ([completion.cpp](https://github.com/ggml-org/llama.cpp/blob/master/tools/completion/completion.cpp)). But `--context-shift` is off by default, and the server then stops at the end of the window ([server README](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md)).
- **StreamingLLM** showed why the first rows matter. A cache with only the newest rows fails once the text is longer than the cache. With the first few tokens kept as well, most of the quality comes back ([the paper](https://arxiv.org/abs/2309.17453)). Its authors add that the model still knows only the newest tokens ([their FAQ](https://github.com/mit-han-lab/streaming-llm)).

## Common mistakes

- Running `<|im_end|>` after the reply and again before the next message.
- Starting the positions at 0 again after a move, or rotating the keys the wrong way.
- Forgetting half a turn. The text must begin with `<|im_start|>`.
- Leaving `\r` at the end of a line, or not flushing.
- Counting the message but not the reply when you check the room.

## Explain it back

1. How many tokens did your two designs read in the worst case, and how many times the floor is that?
2. Why does a rule with a fixed number of turns do well in one chat and badly in the other?
3. After a move, which two things about an old row are right, and which one is not?
4. Your engine gets ten times as fast at reading. Which design do you choose then, and which limit did you have in mind?
