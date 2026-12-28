## What you are building

One agent is the simplest design. Many people use several agents working together. Your program will list every call made by four designs: one agent, parallel agents, a manager with workers, and a debate. Then any call list can be priced with the tools you already built.

The four team designs here are **our own simple assumptions**, not the paper's. They are a reasonable sketch of how such teams work, with sizes chosen to keep the arithmetic clear. Real systems differ.

## The idea

All designs use the same SHAPE as stage 7 and the same call format as stage 8, `new hit C`. A DESIGN file adds the team:

```
{"topology": "manager", "agents": 2, "rounds": 1, "message": 4, "shape": {...}}
```

`agents` is N, `rounds` is R and `message` is M, the tokens in one message between agents. N and R are at least 1.

Two ideas are used throughout. `loop(p, a)` means the stage 7 agent with `prompt` set to p and `answer_tokens` set to a. A **growing conversation** is the stage 8 split: the first call is all new, and each later call hits the whole previous prompt. **Caches are never shared** between agents or between conversations. Every new conversation starts all new.

### The four designs

Use the shape: prompt 100, steps 1, step_tokens 10, tool_tokens 20, answer_tokens 5, and N = 2, R = 1, M = 4. Here `loop(100, 5)` gives the calls `(100, 10)` and `(130, 5)`, and as a growing conversation `100 0 10` and `30 100 5`.

**single.** Just loop(prompt, answer_tokens) as a growing conversation. N, R and M may be missing. Output: `100 0 10`, `30 100 5`.

**parallel.** N separate copies of the single agent, each its own conversation, then one synthesising call. That call is all new, has prompt `prompt + N*answer_tokens` and completion `answer_tokens`. R and M may be missing. Output: the two lines above twice, and `110 0 5`. That is 5 calls.

**debate.** Each of N agents runs loop(prompt, M), so its last call writes M tokens, not the answer size. Then, in the same conversation, it makes R more calls that each write M. Each of these has a prompt equal to its previous call's prompt plus `N*M`, which covers its own last message and the N - 1 others. At the end there is one all-new call with prompt `prompt + N*M` and completion `answer_tokens`. Output for each agent: `100 0 10`, `30 100 4`, `8 130 4`. Twice, then `108 0 5`. That is 7 calls.

**manager.** The manager is one growing conversation, starting at `prompt`. In each of R rounds it makes a call that writes `N*M` tokens (its instructions). Then N workers each run loop(prompt + M, answer_tokens), each a new conversation. Here `prompt` is always the one from SHAPE, in every round. It is not the manager's prompt, which keeps growing. Then the manager's next prompt is its last prompt plus `N*M` plus `N*answer_tokens`. After the last round, one more manager call writes `answer_tokens`.

Work the small example for the manager by hand:

1. What is the first manager call: its prompt, and how many tokens does it write?
2. What does each worker's conversation look like? Remember that a worker's prompt starts at prompt + M.
3. What is the next manager prompt, and what are the hit tokens of the last call?

The manager has 6 calls. A check on all four: the number of calls and the sum of `new + hit + C` over all lines are single 2 and 245, parallel 5 and 605, debate 7 and 885, manager 6 and 737.

## Your task

Add the command

```
python main.py design DESIGN
```

Print the calls of the whole design as `new hit C` lines, one per call. The order of the lines does not matter. Build it from small functions that you can test alone. Ask yourself these questions in order:

1. Which of your stage 7 and 8 functions gives a growing conversation for a start prompt and a last-call size?
2. Does `single` match the example before you write anything else?
3. How many conversations does `parallel` have, and what is its final call?
4. For `debate`, how many extra calls does each agent's conversation get after its first loop, and what is the final call?
5. For `manager`, how does the manager's prompt change from one round to the next, and where do the workers fit in?

An unknown topology must make the program exit with a nonzero code and a message. For `single` the fields `agents`, `rounds` and `message` may be missing.

For the sample plan in `data/plan.json` (three agents, one manager round, two debate rounds): single makes 6 calls, `three-parallel` 19, `manager-of-three` 20 and `debate-of-three` 25.

## How it is tested

The test checks that your lines for each design have the right calls, ignoring order, and that an unknown topology fails. The tolerance for numbers is 1e-6 relative; these are whole numbers, so they should match exactly.

## Common mistakes

- Giving a worker the manager's cache. Every worker conversation starts all new.
- Using `answer_tokens` for the end of a debate agent's loop. It is M there.
- Forgetting the manager's `N*answer_tokens` in the next prompt, or its `N*M`.
- Giving the final debate or parallel call hits. It is all new.
- Making the worker prompt `prompt` instead of `prompt + M`.

## How real systems do it

Real multi-agent systems pay for each agent's full context on every call, so the call lists in this stage are the real cost driver, not the number of agents alone. The Anthropic write-up reports that multi-agent systems use about 15 times the tokens of chat, and that only high-value tasks justify that cost. The four topologies here are our own simple assumptions and not measured systems, so treat their absolute numbers as a sketch of the trade-off.

## Explain it back

Why is a debate so much more expensive than a single agent, even with the same shape? Which of the three parts of energy grows most?
