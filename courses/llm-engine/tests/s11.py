"""Stage 11: greedy generation with a key-value cache (`generate MODEL N`), compared live with llama.cpp."""
import importlib.util
import struct
import sys
from pathlib import Path


def _load_kit():
    name = "llm_kit"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parent / "kit.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


kit = _load_kit()
G = kit.G
from crux_test import Fail  # noqa: E402


PROMPTS = [
    "The capital of France is",
    "def fibonacci(n):\n    \"\"\"Return the n-th Fibonacci number.\"\"\"\n",
    "<|im_start|>user\nName three primary colors.<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n",
    "<|im_start|>user\nWhat is 12 times 12?<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n",
    "The quick brown fox jumps over the lazy dog. The quick brown fox",
    "Monday, Tuesday, Wednesday,",
    "<|im_start|>user\nTranslate 'good morning' into Spanish.<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n",
    "import numpy as np\n\nx = np.array([1, 2, 3])\nprint(",
]
LONG = "Here is a list of the numbers from one to one hundred, written out in words: one, two, three, four, five,"
N = 32


def ids_of(llm, model, text):
    return [int(x) for x in llm.run(["tokenize", model], stdin=text.encode()).text().split()]


def top2(llm, model, ids, start, count):
    """(top id, gap to the second) at positions start .. start+count-1, from the learner's `logits` command."""
    out = llm.run(["logits", model, 2], stdin=" ".join(map(str, ids)).encode(), timeout=180).lines()
    res = []
    for line in out[start:start + count]:
        p = line.split()
        res.append((int(p[0]), float(p[1]) - float(p[3])))
    return res


def run(ctx):
    llm = kit.compile_main(ctx)
    model = kit.model_path()
    prompts = ctx.rng.sample(PROMPTS, 4)
    compared = 0
    with kit.LlamaServer(threads=min(8, kit.physical_cores())) as server:
        for text in prompts:
            shown = f"`llm.exe generate MODEL {N}` with the prompt {kit.clip(repr(text), 150)}"
            out = llm.run(["generate", model, N], stdin=text.encode(), timeout=120, about=repr(text)).text()
            try:
                ours = [int(x) for x in out.split()]
            except ValueError:
                raise Fail(f"{shown}: the output is not token ids.", "ids on one line", kit.clip(out)) from None
            if len(ours) > N:
                raise Fail(f"{shown} printed more than {N} tokens.", f"at most {N}", str(len(ours)))
            if any(t in kit.STOP_IDS for t in ours):
                raise Fail(f"{shown}: the stop token must end generation and not be printed.", None, kit.clip(out))
            prompt = ids_of(llm, model, text)
            # 1. The cache: each generated token must be the top token of a full run over prompt + tokens so far.
            if ours:
                top = top2(llm, model, prompt + ours, len(prompt) - 1, len(ours))
                for k, (best, gap) in enumerate(top):
                    if best != ours[k] and gap > 0.3:
                        raise Fail(f"{shown}: token {k + 1} of your output ({ours[k]}, {kit.decode([ours[k]])!r}) is "
                                   "not the top token when your own `logits` runs the whole sequence again "
                                   f"(that gives {best}, {kit.decode([best])!r}). The key-value cache gives a "
                                   "different answer from running everything at once: check the positions used for "
                                   "rotary embedding and which cache rows attention reads. If those are right, check "
                                   "that a batch of tokens and a single token go through the same arithmetic in the "
                                   "same order: here your own top two differ by more than 0.3.",
                                   " ".join(map(str, ours[:k] + [best])), " ".join(map(str, ours[:k + 1])))
            # 2. llama.cpp: its greedy tokens, fed to your model one position at a time (teacher forcing).
            theirs = server.greedy(prompt, N)
            kit.compare_greedy(ours, theirs, shown, kit.decode)
            seq = [t for t, _ in theirs if t not in kit.STOP_IDS]
            seq = seq[:next((i for i, (t, _) in enumerate(theirs) if t in kit.STOP_IDS), len(seq))]
            mine = top2(llm, model, prompt + seq, len(prompt) - 1, len(seq))
            n = 0
            for k, ((best, _), (tok, gap)) in enumerate(zip(mine, theirs)):
                if gap < kit.NEAR_TIE:
                    continue
                n += 1
                if best != tok:
                    raise Fail(f"{shown}: fed llama.cpp's own greedy text, your model's top token at step {k + 1} "
                               f"is {best} ({kit.decode([best])!r}) but llama.cpp's is {tok} ({kit.decode([tok])!r}), "
                               f"and llama.cpp was sure (gap {gap:.2f} in log-probability).",
                               kit.clip(kit.decode(seq[:k + 1]), 400), kit.clip(kit.decode(seq[:k] + [best]), 400))
            compared += n
            print(f"{n} confident llama.cpp tokens matched: {kit.clip(repr(text), 60)}", file=sys.stderr)
    if compared < 30:
        raise RuntimeError("llama.cpp was nearly undecided too early on every prompt, so too few tokens could be "
                           "compared. This is a problem with the test, not your code.")
    # The key-value cache: generating 24 more tokens after a long prompt must cost far less than reading the
    # prompt 24 more times.
    long_prompt = LONG * 3
    llm.run(["generate", model, 1], stdin=long_prompt.encode(), timeout=120)  # warm up: file in memory
    one = min((llm.run(["generate", model, 1], stdin=long_prompt.encode(), timeout=120) for _ in range(2)),
              key=lambda r: r.seconds)
    many = min((llm.run(["generate", model, 25], stdin=long_prompt.encode(), timeout=300) for _ in range(2)),
               key=lambda r: r.seconds)
    got = len(many.text().split())
    if got < 25:
        raise Fail("Generating 25 tokens after a prompt that counts in words stopped early.", "25 tokens", str(got))
    ratio = many.seconds / one.seconds
    print(f"1 token after a {len(ids_of(llm, model, long_prompt))}-token prompt: {one.seconds:.2f} s; 25 tokens: "
          f"{many.seconds:.2f} s", file=sys.stderr)
    if ratio > 3.0:
        raise Fail(f"After a long prompt, 1 token took {one.seconds:.2f} s and 25 tokens took {many.seconds:.2f} s, "
                   f"{ratio:.1f} times as long. With a key-value cache each new token only runs itself through the "
                   "model, so 25 tokens should take well under 3 times as long as 1. Is the whole prompt run again "
                   "for every new token?", "under 3 times", f"{ratio:.1f} times")
