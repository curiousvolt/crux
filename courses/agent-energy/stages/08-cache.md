## The situation

Your agent does research jobs at night. A short job takes 30 steps, a long one 300. In each step the agent writes 150 tokens and gets a search result of 800 tokens. All of it goes into the history, which is sent again with the next call.

- **Energy.** One card works on 64 long jobs side by side, for 8 hours. It has 240 watts for reading and looking back. That makes 108 kilojoules for each job, or **360 joules for each step**.
- **Time.** An agent that no longer has a result must search again, and that takes 10 seconds. A long job may lose 1,000 seconds in this way. That is 100 repeated searches in 300 steps, or **33 in 100 steps**.

Short jobs get the same for each step.

## The idea

A model server can keep the work of reading a prompt. This is a **prompt cache**. If the next prompt starts with exactly the same text, that part is a **hit**, and only the rest is **new**. The paper from stage 3 measured about 0.042 J for a new token and 0.003 J for a hit.

Two things do not change. The model still looks back at the whole prompt, new and hit. And a cache only knows the *start* of a text: if you take something out of the middle, everything behind it is new.

So an agent that keeps its whole history reads little at each call, because the last prompt is the start of the next one. But it looks back at more and more. An agent that clears old steps has less to carry, and it may miss them later.

## The decision

What should your agent do with its old steps? These designs all work:

- **Clear in blocks.** When the history is over some size, clear many old steps at once. Then leave it alone until it is full again. The size is the same for every job.
- **Let the room grow.** The longer the job has run, the more steps may stay. Long jobs remember more and pay more for each call.
- **Clear when it has paid.** Add up what the old steps cost in every call. Clear them when that sum has passed the price of one clearing.

In each design you also choose how many steps stay.

**Shortcuts that fail:** keeping everything; always sending the last 30 steps; and keeping only the newest few.

## The floor

The material is a token in a prompt. It costs `eP_new` or `eP_hit` to read, and `eKV` for each look back. Work with these rates: 0.042, 0.003 and 0.000017 joules.

Every call must hold two things, whatever your design: the first prompt of 2,000 tokens, and the newest step of 950 tokens. Which of the two can be a hit? The model writes 150 tokens and looks back at the whole prompt for each one. Work out the joules for one step. That is the floor for energy. (The test adds the answer call at the end, so its floor is a little higher.)

The floor for repeated searches is 0. Which design reaches it, and what does its call number 300 cost?

Then predict the joules a step of your own design in a job of 300 steps. How often does it clear, and how many tokens does it read as new each time?

## The limits

| Cost | Limit | Who needs it |
|---|---|---|
| Reading and looking back, 30 and 300 steps | 360 J a step | the card, which has one night for all jobs |
| Repeated searches, 30 and 300 steps | 33 in 100 steps | the job, which may lose 1,000 seconds |

**Question the requirement.** A repeated search takes 10 seconds because the agent asks the search service again. What if your program kept every result in a file of its own? Which limit would move, and what would you then do with your design?

## Your task

Add three commands. The first two list and price the calls of an agent that keeps everything. Stage 9 builds on them.

**1.** `python main.py cache SHAPE` prints the calls of stage 7 as lines `new hit C`. The first call is all new. For every later call, `hit` is the whole prompt of the call before it, without what that call wrote, and `new` is the rest. For prompt 100, 2 steps, 10 step tokens, 20 tool tokens and 5 answer tokens:

```
100 0 10
30 100 10
30 130 5
```

**2.** `python main.py cache-energy RATES SPLIT_CALLS` reads such lines and prints four numbers for all calls together: `prefill`, `decode`, `context` and `total`, each on its own line after its name. Prefill is `eP_new*new + eP_hit*hit`, decode is `eC*C`, and context is `eKV*K`, where the prompt in K is `new + hit`. An empty file gives zeros. The sample `data/shape.json` with `data/rates.json` gives:

```
prefill 342.0
decode 6181.25
context 97.94125
total 6621.19125
```

**3.** `python main.py history RATES SHAPE` is your design. For each call it prints the numbers of the steps whose text is sent, counted from 0, smallest first. Print `none` for the first call. Keeping everything in a job of 3 steps looks like this:

```
none
0
0 1
0 1 2
```

- The last line is the answer call, so there are `steps + 1` lines.
- The newest step is always there.
- A step that was left out does not come back.
- A real agent does not know how long its job will be. A line may depend on the calls before it, but not on `steps`.

Write one function that turns the calls of stage 7 into `new hit C`, because stage 9 needs it.

## How it is tested

The test compares `cache` and `cache-energy` with the right answers. Then it runs `history` for 30 and for 300 steps with the sizes above, and prices each line. The hit is the first prompt plus all steps that stand at the same place as in the call before.

For the repeated searches it uses **a model that we invented**. Every call after the first uses one earlier step. The step before is the most likely one. A step from two steps ago is half as likely, one from three steps ago a third, and so on. The test works out the exact average, so there is no luck in it.

The energy leaves out writing, which is the same in every design here. It also leaves out what a repeated search adds to the history, so a design that forgets much looks a little cheaper than it is.

## Measure it, then break it

Run the tests and compare them with your prediction. Then build a design with another rule, not only another number. The record needs the costs of two designs.

**Delete.** The first prompt is in every call. Run `cache` and `cache-energy` on `data/shape.json`, then with `prompt` at 500 instead of 2,000. How much of your floor is that prompt?

**Break it.** Clear smaller blocks, and clear them more often, until a limit stops you. Which one is it? If you go on, your agent clears one step at every call. What is new in each of its prompts then?

## How real systems decide

- **The Claude API** can clear old tool results on the server. By default it starts when a prompt is over 100,000 tokens, and it keeps the 3 newest tool uses. Its page says that clearing breaks the cached start, and it has a setting for the least number of tokens to clear each time ([Claude: context editing](https://platform.claude.com/docs/en/build-with-claude/context-editing)).
- **OpenHands**, a coding agent, waits until the history has more than 240 events and cuts it to about half. It keeps the first 2 events and the newest, and a model writes a summary of what lies between ([llm_summarizing_condenser.py](https://raw.githubusercontent.com/OpenHands/software-agent-sdk/main/openhands-sdk/openhands/sdk/context/condenser/llm_summarizing_condenser.py)). A summary costs written tokens, which this stage does not price.
- **A cache you pay for** has two more costs. Anthropic asks 1.25 times the normal price for text that is stored for 5 minutes, and after 5 minutes without use it is gone ([Claude: prompt caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)). Our rule has neither.

## Common mistakes

- Counting what the last call wrote as a hit. In this course only its prompt is one.
- Using only the new tokens in K. The model looks back at the hits too.
- Using `eP` from stage 3 in place of the two new rates.
- Numbering the steps from 1, or forgetting the answer call.

## Explain it back

1. How many times the floor does each of your two designs cost at 300 steps? How much of that is reading again after a clearing, and how much is carrying old steps?
2. Always sending the last 30 steps keeps the history short, and it fails. Explain that to someone who has not read this page.
3. Keeping everything passes at 30 steps and not at 300. Which part of its cost grows with the square of the number of steps?
4. The search service becomes ten times slower. Which limit changes, and what do you change in your design?
