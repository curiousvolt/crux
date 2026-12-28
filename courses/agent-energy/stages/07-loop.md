## What you are building

You can now price any list of calls. The next question is where the list comes from. In this stage you write the list for one kind of AI agent: a single agent that works in steps and keeps its whole history. Its calls get longer and longer, and that growth is what makes agents costly.

## The idea

### Agent and tool call

An **agent** is a program that uses a model in a loop. The model is asked what to do, it writes a short step, and often that step asks for a **tool call**: running a search, reading a file, running code. The program runs the tool and puts the result, as text, back into the history. Then it asks the model again. After some steps the agent writes a final answer.

Only the model's energy is counted in this course. The tool's own work, such as a web search, is outside it.

### Why history grows

The model does not remember earlier calls by itself. Each call must be sent the full conversation again: the original prompt, every step written so far and every tool result. So each prompt is longer than the one before. Prefill and looking back both grow.

### The shape of a task

We describe an agent by a **SHAPE**, a JSON file of whole numbers:

```
{"prompt": 2000, "steps": 5, "step_tokens": 150, "tool_tokens": 800, "answer_tokens": 400}
```

- `prompt`: tokens of the first prompt.
- `steps`: how many step calls the agent makes before it answers. It may be 0.
- `step_tokens`: tokens the model writes at each step.
- `tool_tokens`: tokens of each tool result.
- `answer_tokens`: tokens in the final answer.

Real agents vary from step to step. We use the same size each time, to keep the model simple.

### The calls

Number the step calls from 0. Call j reads `prompt + j*(step_tokens + tool_tokens)` tokens and writes `step_tokens`. Each step adds what the model wrote and the tool's reply to the history. Then comes one more call, the answer call. It reads `prompt + steps*(step_tokens + tool_tokens)` and writes `answer_tokens`. So the total number of calls is `steps + 1`.

For a small shape with prompt 100, 2 steps, 10 step tokens, 20 tool tokens and 5 answer tokens, the calls are:

```
100 10
130 10
160 5
```

The first step reads 100. After it, the history holds the 10 tokens written and the 20 of tool result, so the next call reads 130. After the second step it is 160. The answer call reads 160 and writes 5.

## Your task

Add the command

```
python main.py loop SHAPE
```

Print one line per call, `P C`, in order, whole numbers.

For the shape above in the idea section, the output is the three lines shown. For the full sample shape:

```
2000 150
2950 150
3900 150
4850 150
5800 150
6750 400
```

With `steps` equal to 0 there is only the answer call. For prompt 100 and answer tokens 5, the output is `100 5`.

Do not print anything else. The output is a calls file, so you can save it and give it to `task` from stage 4.

Write a function that takes the five numbers and returns the list of calls. Stages 8, 9 and 11 call it. Keep it separate from reading the file and printing.

You can check yourself by saving the output and running `task`. For the sample shape and `data/coeffs.json` you should get `calls 6`, `prompt 26250`, `completion 1150`, `reads 5761250.0` and `total 6699.19125`.

## How it is tested

The test gives several shape files and compares the printed lines with the correct calls, in order. It also runs shapes with `steps` set to 0, which is allowed. Whole numbers are compared exactly.

## Common mistakes

- Adding only `tool_tokens` to the next prompt and forgetting the step the model wrote. Both are added.
- Counting calls from 1 in the formula, so the first call gets a longer prompt than `prompt`.
- Making `steps` calls in total, so the answer call is missing. There are `steps + 1`.
- Giving the answer call the step size instead of `answer_tokens`.
- Doing something odd when `steps` is 0, instead of printing a single call.

## How real systems do it

Real agent systems do not let the history grow without limit. Many cut old tool results, summarise earlier steps, or start a fresh conversation for a sub-task. Each choice changes the prompt sizes in this stage's list, and so the energy, at the risk of losing details the model still needs. The Anthropic write-up reports that agents use about 4 times the tokens of chat, so the history length is the first number to measure.

## Explain it back

If you double `steps`, does the energy of the task double? Compare the prefill and the looking back, and say which grows faster. What would a cap on the history length do to this comparison?
