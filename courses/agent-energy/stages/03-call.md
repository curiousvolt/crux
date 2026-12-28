## What you are building

Now you can put a price on one call. The energy of a call has three parts: reading the prompt (prefill), writing the completion (decode), and the looking back you counted in stage 2. Each part is a count of tokens times a rate in joules per token. Your program prints all three parts and their sum.

## The idea

### The three-term law

A 2026 research paper, "Prefill, Decode, and Context: A Measured Energy Law for Agentic LLM Serving" (Wu and others), measured the energy of about a million model calls on GPUs and found that one short rule fits well. For a call with P prompt tokens and C completion tokens, with K as in stage 2:

```
energy = eP*P + eC*C + eKV*K
```

The three rates are:

- **eP**: joules for each prompt token read.
- **eC**: joules for each completion token written.
- **eKV**: joules for each look back.

The paper is one source for the rates. This course uses the rule as a tool, and you will find the rates yourself from data in stage 5.

### What the rates look like

The sample file `data/coeffs.json` holds the paper's main fit:

```
{"eP": 0.016, "eC": 5.375, "eKV": 1.7e-5}
```

Look at the sizes. Writing one token costs about 336 times as much as reading one. The reason is that reading the prompt happens in a few big parallel steps, while writing needs one step per token. Each of those steps has to read the model's weights from memory, and that read costs time and energy. A prompt shares one weight read across all of its tokens, so it costs much less per token. A single look back is very small, but there can be a very large number of them. For P = 2000 and C = 400, K is about 880,000.

### Limits

These rates came from one model of 9 billion parameters, running on particular NVIDIA cards. Another model or card will have different rates, sometimes very different. They cover the GPU's energy only: no processor, no cooling, no network. They say nothing about the energy of Claude or other hosted models, whose hardware and software we do not know. Treat the sample file as a reasonable starting point and not as a fact about every machine.

## Your task

Add the command

```
python main.py call COEFFS P C
```

`COEFFS` is a JSON file like the one above. P and C are whole numbers. Print four lines, in this order:

```
prefill N
decode N
context N
total N
```

`prefill` is `eP*P`, `decode` is `eC*C`, `context` is `eKV*K`, and `total` is the sum. Use your stage 2 function for K.

Examples with the sample file:

```
python main.py call coeffs.json 2000 400
prefill 32.0
decode 2150.0
context 14.959999999999999
total 2196.96
```

```
python main.py call coeffs.json 10 4
prefill 0.16
decode 21.5
context 0.000816
total 21.660816
```

With C = 0 the decode and context lines are 0. Print numbers in full, without rounding. They are accepted within one part in a million, or 1e-9 absolute near zero, so the long tail of digits in `14.959999999999999` does not need to match.

Write a function that takes the three rates, P and C and returns the three parts. Stage 4 will call it many times.

## How it is tested

The test runs your command with several rate files and several values of P and C, including C = 0 and P = 0, and compares all four lines with the correct values. The lines must be in the order above, with one space between name and number. The tolerance is 1e-6 relative, or 1e-9 absolute near zero.

## Common mistakes

- Multiplying the rates by the exact count in one place and the formula in another. Use one K function, the formula from stage 2.
- Reading the JSON keys wrongly. They are `eP`, `eC` and `eKV`, with those capitals.
- Printing the lines in another order.
- Printing a total that is not the sum of the three printed parts.
- Converting P and C to decimals in a way that breaks very large values. Whole numbers are fine in Python.

## How real systems do it

The paper's serving engine, SGLang, reuses the cached work for any prompt prefix it has seen before, so a repeated prompt costs far less to read. The rates were fitted to that setup, and a server without prefix caching shows a different ratio: the paper measures about 115 to 120 times at uncached batch size 1, against about 335 times with the cache. A set of fitted rates therefore describes one engine, one model and one batch regime, and it is only as good as the setup it came from.

## Explain it back

In the example with P = 2000 and C = 400, which of the three parts is largest, and which is smallest? What would you change in an agent's design to shrink the largest part?
