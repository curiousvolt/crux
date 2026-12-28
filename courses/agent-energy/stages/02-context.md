## What you are building

In stage 1 you measured the energy of a call. To predict energy without measuring, we need to know what makes a call cost more. One cause is easy to miss: while the model writes, it keeps looking back at everything that came before. In this stage you count that looking back, two ways: exactly, and with a short formula.

## The idea

### Prompt and completion

The text you send to a model is the **prompt**. The text it writes back is the **completion**. Both are counted in tokens. We call the prompt length **P** and the completion length **C**. Both are whole numbers, 0 or more.

### Reading, then writing

A model call has two phases. In **prefill** the model reads the whole prompt in one go, like reading an exam question before you answer. In **decode** it writes the completion one token at a time, like writing the answer word by word. Each new token can only be chosen after the one before it, so decode cannot be done all at once.

### Why it looks back

To choose the next token, the model must take into account every token so far: the whole prompt and every token it has already written. It does not remember them in a loose way. For each earlier token it keeps a set of keys and values, one set for each layer of the model, in the GPU's memory. This stored set is the **KV cache**. Think of notes kept in a drawer. The notes save the model from reading the prompt again from scratch. But for every new token it still has to go through all the notes, and the pile grows as it writes.

So we count the notes. Token number **j** of the completion (j from 1 to C) looks back at the P prompt tokens and the j - 1 tokens already written. That is `P + j - 1` tokens. The total number of looks over the whole completion is called the **context reads**, written **K**.

Take P = 3 and C = 2. The first new token looks back at 3 tokens. The second looks back at 3 + 1 = 4. So K = 3 + 4 = 7.

### A shortcut

Adding up C numbers is fine for 2, but a completion may have thousands of tokens. A formula gives nearly the same answer without a loop:

```
K is about P*C + C*C/2
```

Here is where it comes from. Each of the C tokens looks back at all P prompt tokens, which gives P*C. On top of that, token j also looks back at the j - 1 tokens before it. Those extra looks are 0, 1, 2, and so on up to C - 1, and that sum is close to C*C/2.

For P = 3 and C = 2 the formula gives 3*2 + 2*2/2 = 8, while the exact count is 7. The formula is a little too large. Your task includes finding out by how much, and why. From stage 3 on, the course uses the formula as K, so every later stage uses the same value.

## Your task

Add the command

```
python main.py context P C
```

where P and C are whole numbers. Print two lines:

```
exact N
formula N
```

`exact` is the sum you get by counting, token by token. Do not use the shortcut for this line. `formula` is `P*C + C*C/2`.

Examples:

```
python main.py context 3 2
exact 7
formula 8.0

python main.py context 2000 400
exact 879800
formula 880000.0
```

With C = 0 both numbers are 0 (the formula prints `0.0`, which is fine).

Print numbers in full, as `print(x)` does. A number is accepted within one part in a million, so `880000` and `880000.0` are both right. Write the formula as a function `context_reads(prompt, completion)` that returns the number. Stages 3, 4 and 8 call it.

## How it is tested

The test runs your command for several pairs, including C = 0, P = 0 and large values, and checks both lines against the correct values. Numbers must be within 1e-6 relative error, or 1e-9 absolute near zero. The `exact` line must come from the counting rule, so it differs from the formula whenever C is above 0.

## Common mistakes

- Using the formula for the `exact` line. They differ by a small amount, and the test notices.
- Counting from 0 instead of 1, so the first token looks back at P + 1 tokens instead of P.
- Using `C*C/2` with whole-number division in a way that loses the half.
- Forgetting that the order is `P C`, not `C P`.

## How real systems do it

Serving engines keep this KV cache in GPU memory for every request, and that memory often limits how many requests a GPU can serve at once. The paper this course uses finds that the KV-context term does not shrink when requests are batched, because each request still reads its own cache. So the look-back cost grows with the length of each conversation, and batching does not remove it.

## Explain it back

The formula is larger than the exact count. By how much, in terms of C? Why does that gap hardly matter when C is large? Why does the memory for this cache, not the arithmetic, limit how many conversations a GPU can serve at once?
