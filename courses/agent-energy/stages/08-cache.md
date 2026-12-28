## What you are building

In stage 7 each call re-sent the whole history. Most of it is the same text as in the previous call. Model servers know this, and many offer a **prompt cache**: if a prompt starts with text the server has already read, it reuses that work and only reads the new part. In this stage you split each call into new and reused tokens, and you price the saving.

## The idea

### What a prompt cache is

Think of reading a long report. If someone hands you the same report again with two new pages at the end, you do not start over. You skip to the new pages. A prompt cache works the same way, but only for the start of a prompt: the server stores its work on a prefix, and if the next prompt begins with exactly that text, that part is a **hit**. The tokens after it are **new**, and they are read in full.

The cache here concerns prefill only. Writing the completion and looking back are not affected.

### Two prefill rates

A hit token is read far more cheaply than a new one. The paper from stage 3 measured about 0.042 J for a new token and about 0.003 J for a hit token. The pooled rate `eP = 0.016` you used before is a blend of the two, which is why there are now two rates. The sample file `data/rates.json` is:

```
{"eP_new": 0.042, "eP_hit": 0.003, "eC": 5.375, "eKV": 1.7e-5}
```

### Our rule for what counts as a hit

This is a rule we chose to keep things simple, and real servers may differ. In one agent's conversation:

- The first call is all new.
- For every later call, the **hit** tokens are the whole previous prompt, and the **new** tokens are the rest of this prompt.

The previous call's prompt, not its completion, is what counts as cached. So the new part of each later call includes the step the model wrote and the tool result. For the stage 7 sample the first call is 2000 new, 0 hit. The second has a 2950 prompt, so its hit is 2000 and its new part is 950.

Looking back is not changed: it still uses the whole prompt, new plus hit.

A call is written as `new hit C`. The prompt is `new + hit`.

## Your task

Add two commands.

```
python main.py cache SHAPE
```

Print the calls of the stage 7 agent as `new hit C` lines, in the order they happen. For the small shape (prompt 100, 2 steps, 10 step tokens, 20 tool tokens, 5 answer tokens):

```
100 0 10
30 100 10
30 130 5
```

For the sample shape:

```
2000 0 150
950 2000 150
950 2950 150
950 3900 150
950 4850 150
950 5800 400
```

and

```
python main.py cache-energy RATES SPLIT_CALLS
```

`SPLIT_CALLS` is a file with lines `new hit C`. For all the calls together, print four lines:

```
prefill N
decode N
context N
total N
```

- `prefill`: `eP_new*new + eP_hit*hit`, summed over the calls.
- `decode`: `eC*C`, summed.
- `context`: `eKV*K`, summed, where K for each call uses `P = new + hit`.
- `total`: the sum of the three.

For the small calls above and `data/rates.json`: prefill 7.41, decode 134.375, context 0.0546125, total 141.8396125.

Save the output of `cache` for the sample shape and run `cache-energy` on it. You get prefill 342.0, decode 6181.25, context 97.94125 and total 6621.19125. If every token is new, the same calls cost a prefill of 1102.5 and a total of 7381.69125. The cache saves about 69 percent of the prefill energy and about 10 percent of the total.

Why so little in total? Decode is about 93 percent of this agent's energy at these rates.

Numbers are accepted within 1e-6 relative error (1e-9 absolute near zero). Print them in full. Split your stage 7 function from the splitting, since stage 9 uses both: one function returns `(P, C)` calls, another turns a growing conversation into `(new, hit, C)`.

## How it is tested

The test checks `cache` on several shapes, including `steps` equal to 0, line by line, and checks `cache-energy` on split-call files against the formulas above, within the tolerance above. An empty calls file gives zeros.

## Common mistakes

- Using the previous prompt plus its completion as the hit. In this course the hit is the previous prompt only.
- Counting the first call's tokens as hits.
- Using only the new tokens in K. The whole prompt is looked back at.
- Using `eP` from stage 3 instead of the two new rates.
- Forgetting that `new + hit` is the prompt, and mixing it with C.

## How real systems do it

Real prompt caches charge for writing as well as for reading. Anthropic's pricing page charges 1.25 times the base input price for a 5-minute cache write, and 0.025 to 0.1 times the base input price for a cache read, depending on the model, and the default lifetime of an entry is 5 minutes. Each use of the entry refreshes that lifetime at no extra cost. The rule in this stage ignores both the write cost and the lifetime, so its saving is a best case: a prefix that is written and never read again costs more with the cache than without it. The paper's engine, SGLang, reuses any prompt prefix it has already computed, which is closer to this best case.

## Explain it back

The cache saved 69 percent of prefill but only 10 percent of the total here. What would have to change about the agent for the cache to save a much larger share of the total? Real caches also expire. How would a 5-minute lifetime change the saving for an agent that pauses for ten minutes between steps?
