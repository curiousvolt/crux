# Agent energy course: contract

Platform rules are in the root `CONTRACT.md` (sections 2 and 4 to 9). This file replaces its section 3 for this course.

**What the learner ends with:** a command-line calculator that estimates the energy of an agent design (one agent, parallel agents, a manager with workers, or a debate) before it is run, and ranks designs.

**Reader:** knows basic Python, no machine learning, school algebra only. Python standard library only, in solutions and tests. The energy law comes from a paper; it is a tool here, not the subject.

## Words

- **Prompt tokens P**: what a call reads. **Completion tokens C**: what it writes. Whole numbers, 0 or more.
- **Context reads K**: while writing, the model looks back at everything so far for every new token. `K = P*C + C*C/2`.
- **Energy of a call**, joules: `eP*P + eC*C + eKV*K`.
- With caching, the prompt splits into **new** and **hit** tokens, `P = new + hit`, and prefill is `eP_new*new + eP_hit*hit`. K uses the whole P.

## Output rules

One item per line, `name value` with a single space unless stated. Print numbers in full (`print(x)` is right); do not round. Tests accept a relative error of 1e-6, or 1e-9 absolute near zero, unless stated. Files are UTF-8; text input files have one record per line and may have a blank last line. Exit code 0 on success.

## Files

- **COEFFS** (simple): `{"eP": 0.016, "eC": 5.375, "eKV": 1.7e-5}`
- **RATES** (cached): `{"eP_new": 0.042, "eP_hit": 0.003, "eC": 5.375, "eKV": 1.7e-5}`
- **CALLS**: lines `P C`. **SPLIT CALLS**: lines `new hit C`.
- **SHAPE**: `{"prompt": 2000, "steps": 5, "step_tokens": 150, "tool_tokens": 800, "answer_tokens": 400}`
- **BATCH TABLE**: lines `B eC`, always with a line for B = 1.
- **SERVICE**: `{"watts": 240, "answer_tokens": 100}`: the power of the card above idle while it writes, and the length of every answer.
- **ARRIVALS**: one number on each line, the second at which a request arrives, earliest first.
- **COUNTS**: lines `tasks new_only old_only`: tasks run so far, those that only the new design solved, those that only the old one solved.

## Commands

| # | id | Command | Result |
|---|---|---|---|
| 1 | `measure` | `measure IN` | IN has lines `before_mJ after_mJ seconds idle_watts`: a GPU energy counter in millijoules around a call, the time taken, the idle power. Print one number per line: joules used above idle, `(after - before)/1000 - idle*seconds`, never below 0. |
| 2 | `context` | `context P C` | `exact N`: the sum of tokens looked back at, where token number j (from 1 to C) looks back at `P + j - 1`. `formula N`: `P*C + C*C/2`. |
| 3 | `call` | `call COEFFS P C` | `prefill`, `decode`, `context`, `total`, each in joules, in this order. |
| 4 | `task` | `task COEFFS CALLS` | `calls`, `prompt`, `completion` (sums), `reads` (sum of K **call by call**), `total` (joules). Empty file gives zeros. |
| 5 | `fit` | `fit RECORDS` | RECORDS has lines `P C K E` per task. Print `eP`, `eC`, `eKV`: least squares with no constant term. Accepted within 1e-4 relative of the exact least-squares answer. At least 3 records, always solvable. |
| 6 | `score` | `score COEFFS RECORDS` | `median_error`: median of `abs(predicted - E)/E*100` (E above 0; mean of the two middle values for an even count). `r2`: `1 - sum((E - predicted)^2)/sum((E - mean E)^2)`. |
| 7 | `loop` | `loop SHAPE` | One agent that keeps its history. `steps` calls, then one answer call. Call j (from 0) has prompt `prompt + j*(step_tokens + tool_tokens)` and completion `step_tokens`; the answer call has prompt `prompt + steps*(step_tokens + tool_tokens)` and completion `answer_tokens`. Print CALLS lines in order. `steps` may be 0. |
| 8 | `cache` | `cache SHAPE` and `cache-energy RATES SPLIT_CALLS` | `cache`: the same calls as SPLIT CALLS. The first call is all new. For later calls, hit is the whole previous prompt and new is the rest. `cache-energy`: `prefill`, `decode`, `context`, `total`, summed over the calls. |
| 8 | `cache` | `history RATES SHAPE` | **A decision.** One line for each of the `steps + 1` calls: the numbers of the steps whose text is sent, from 0, going up, or `none`. The newest step is always there, a step that was left out never comes back, and a line does not depend on `steps`. |
| 9 | `design` | `design DESIGN` | Print the SPLIT CALLS of a whole design (below). Order does not matter. |
| 10 | `batch` | `batch RATES TABLE B SPLIT_CALLS` | Decode is multiplied by `eC(B)/eC(1)` from TABLE; nothing else changes. Print `prefill`, `decode`, `context`, `total` (joules per task), then `prefill_share`, `decode_share`, `context_share` in percent of total (all 0 when total is 0). B not in the table: nonzero exit. |
| 10 | `batch` | `serve SERVICE TABLE ARRIVALS` | **A decision.** Lines `start count`, one for each batch: the second at which it starts and the number of requests in it, taken in order. A batch runs at the next size in TABLE and takes `answer_tokens * B * eC(B) / watts` seconds. It starts when the card is free and its last request is there, or later. It depends only on requests that have arrived. |
| 11 | `compare` | `compare RATES TABLE PLAN` | PLAN is `{"batch": 1, "shape": SHAPE, "designs": [{"name": "solo", "topology": "single"}, ...]}`. One line per design, cheapest first: `name calls tokens joules wh times`. `tokens` is the sum of new + hit + C; `wh` is joules/3600; `times` is joules divided by the cheapest design's joules. Names have no spaces. |
| 12 | `quality` | `quality RESULTS` | RESULTS has lines `name passed total joules`: how many test tasks a design got right, out of how many, and its mean energy per task (total is at least 1, joules above 0). In input order print `name rate low high joules_per_correct`. `rate` is passed/total, from 0 to 1. `low` and `high` are the 95% Wilson range below. `joules_per_correct` is joules/rate, or the word `none` when passed is 0. |
| 13 | `choose` | `choose TARGET RESULTS` | TARGET is a rate from 0 to 1. Print `keep name` for each design that no other design beats, lowest joules first. One design beats another when its joules are no higher, its rate is no lower, and at least one of the two is strictly better. Then `pick name`: the lowest joules among designs with rate >= TARGET (on equal joules, the higher rate; if still equal, any), or `pick none`. Then `sure yes` if the picked design's `low` is >= TARGET, else `sure no` (also `sure no` for `pick none`). |
| 13 | `choose` | `trial COUNTS` | **A decision.** One line for each line of COUNTS: `ship`, `stay` or `test N`. There are 200 tasks. With 0 tasks run the answer is `test N`, and after 200 it is `ship` or `stay`. |

Wilson range, with z = 1.96, n = total, p = passed/total: `centre = (p + z*z/(2n)) / (1 + z*z/n)`, `half = z * sqrt(p*(1-p)/n + z*z/(4*n*n)) / (1 + z*z/n)`, `low = max(0, centre - half)`, `high = min(1, centre + half)`. Example: 16 of 20 gives about 0.584 to 0.919.

The success rates in lessons and tests are invented examples and must be labelled so. Quality cannot be worked out from token counts; it has to be measured.

## Designs (stage 9)

DESIGN is `{"topology": "...", "agents": N, "rounds": R, "message": M, "shape": SHAPE}`. N and R are at least 1. An unknown topology gives a nonzero exit. These models are **our own simple assumptions**, not the paper's, and lessons must say so. Caches are never shared between agents or conversations.

Below, *loop(p, a)* is the stage 8 call list with `prompt` = p and `answer_tokens` = a. *growing conversation*: first call all new, later calls hit the whole previous prompt. Use `prompt`, `answer_tokens` from SHAPE.

- `single`: *loop(prompt, answer_tokens)*. N, R, M are ignored and may be missing.
- `parallel`: N times *loop(prompt, answer_tokens)*, then one all-new call with prompt `prompt + N*answer_tokens` and completion `answer_tokens`. R, M are ignored and may be missing.
- `manager`: the manager is one growing conversation. In each of R rounds it makes one call with completion `N*M` (instructions), then N workers each run *loop(prompt + M, answer_tokens)*, and the manager's next prompt is its last prompt + `N*M` + `N*answer_tokens`. After the last round it makes one call with completion `answer_tokens`. The first manager prompt is `prompt`.
- `debate`: each of N agents runs *loop(prompt, M)*, and then, continuing the same conversation, R calls with completion M, where each prompt is its last prompt + `N*M` (its own last message and the N-1 others). Then one all-new call with prompt `prompt + N*M` and completion `answer_tokens`.

## Decision stages

Stages 8, 10 and 13 follow `COURSE_STANDARD.md`. The numbers in their situations, and the models behind their tests, are **our own inventions** and are labelled so in the lessons.

| Stage | Measured at | Costs and limits | Where the limits come from |
|---|---|---|---|
| `cache` | 30 and 300 steps; prompt 2000, step 150, tool 800, answer 400; rates 0.042, 0.003, 1.7e-5 | reading and looking back: 360 J a step; repeated searches: 33 in 100 steps | 64 long jobs in 8 hours at 240 W; 1000 seconds of repeated searches in a long job, 10 seconds each |
| `batch` | 2,000 requests at 1 a second and 5,000 at 10 a second; the A6000 table up to 64 | writing: 120 J an answer; 95 in 100 answers complete within 10 seconds | 30 answers for a watt-hour; visitors leave after 10 seconds |
| `choose` | useless ideas (0.15 only new, 0.15 only old), a gain of 20 points (0.30, 0.10), a gain of 40 points (0.45, 0.05) | useless designs shipped: 6 in 100; better ones missed (20 points): 25 in 100; energy: 2.4 MJ an idea; nights: 6 | 40 useless and 10 good ideas a year; 120 MJ a year; one idea a week |

- **Repeated searches.** Every call after the first uses one earlier step, with a chance in proportion to 1/age, where the newest step has age 1. The test adds up the exact average.
- **Hits in `history`.** The first prompt, and every step from the start on that stands at the same place as in the call before. The energy leaves out writing.
- **Energy of a tested task.** 6,621 + 25,731 J, `solo` and `debate-of-three` from stage 11.
- **Floors.** `cache`: the prompt as a hit and the newest step as new, in every call. `batch`: the best row of the table; one request served alone and at once. `choose`: one night; tasks from the bound E[tasks] * KL(one task) >= KL(the decision), with the two limits on mistakes as the decision.
