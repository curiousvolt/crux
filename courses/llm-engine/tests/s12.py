"""Stage 12: the sampler chain (`sample`), in llama.cpp's order: top-k, top-p, min-p, temperature."""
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

import math  # noqa: E402


def expected(logits, temp, top_k, top_p, min_p, u):
    c = sorted(range(len(logits)), key=lambda i: (-logits[i], i))
    if 0 < top_k < len(c):
        c = c[:top_k]

    def probs(t):
        m = logits[c[0]]
        e = [math.exp((logits[i] - m) / t) for i in c]
        s = sum(e)
        return [x / s for x in e]
    if top_p < 1.0:
        p, cum = probs(1.0), 0.0
        for k, x in enumerate(p):
            cum += x
            if cum >= top_p:
                c = c[:k + 1]
                break
    if min_p > 0.0:
        p = probs(1.0)
        c = [i for i, x in zip(c, p) if x >= min_p * p[0]] or c[:1]
    p = probs(temp if temp > 0 else 1.0)
    cum, pick = 0.0, c[-1]
    for i, x in zip(c, p):
        cum += x
        if u < cum:
            pick = i
            break
    return list(zip(c, p)), pick


def run(ctx):
    llm = kit.compile_main(ctx)
    rng = ctx.rng
    cases = [(0.8, 0, 1.0, 0.0, "temperature only"), (1.0, 5, 1.0, 0.0, "top-k 5"),
             (1.0, 0, 0.9, 0.0, "top-p 0.9"), (1.0, 0, 1.0, 0.1, "min-p 0.1"),
             (0.7, 40, 0.95, 0.05, "llama.cpp's defaults: top-k 40, top-p 0.95, min-p 0.05, temperature 0.7"),
             (1.5, 3, 0.5, 0.0, "top-k 3 then top-p 0.5 at temperature 1.5"), (2.0, 0, 1.0, 0.0, "high temperature"),
             (1.0, 0, 0.0001, 0.0, "a tiny top-p, which still keeps one token"),
             (1.0, 0, 0.8, 0.0, "top-p 0.8 where the second token takes the total past 0.8"),
             (0.9, 0, 0.95, 0.0, "top-p 0.95 where the third token takes the total past 0.95")]
    fixed = {"top-p 0.8 where the second token takes the total past 0.8": [1.0, 0.0, 3.0, 2.0, 0.5],
             "top-p 0.95 where the third token takes the total past 0.95": [2.0, -1.0, 4.0, 3.0, 0.0, -2.0]}
    for temp, top_k, top_p, min_p, what in cases:
        n = rng.choice([6, 20, 200])
        logits = [round(rng.gauss(0, 3), 3) for _ in range(n)]
        if rng.random() < 0.5:
            logits[rng.randrange(n)] = logits[rng.randrange(n)]  # a tie
        if what in fixed:
            logits = fixed[what]
            n = len(logits)
        u = rng.random()
        want, pick = expected(logits, temp, top_k, top_p, min_p, u)
        stdin = f"{temp} {top_k} {top_p} {min_p} {u}\n" + " ".join(map(str, logits)) + "\n"
        shown = f"`llm.exe sample` with {what} and U = {u:.4f} on {n} logits ({kit.clip(' '.join(map(str, logits)), 200)})"
        lines = llm.run(["sample"], stdin=stdin.encode()).lines()
        exp_text = "\n".join(f"{i} {p:.6f}" for i, p in want) + f"\npick {pick}"
        if not lines or not lines[-1].startswith("pick "):
            raise Fail(f"{shown}: the last line must be `pick ID`.", exp_text, kit.clip("\n".join(lines), 800))
        body = lines[:-1]
        if len(body) != len(want):
            raise Fail(f"{shown}: {len(body)} candidates kept, expected {len(want)}.", kit.clip(exp_text, 800),
                       kit.clip("\n".join(lines), 800))
        for k, (line, (i, p)) in enumerate(zip(body, want)):
            parts = line.split()
            if len(parts) != 2 or parts[0] != str(i) or abs(float(parts[1]) - p) > 1e-4:
                raise Fail(f"{shown}: candidate {k + 1} is wrong.", kit.clip(exp_text, 800),
                           kit.clip("\n".join(lines), 800))
        if lines[-1] != f"pick {pick}":
            raise Fail(f"{shown}: the picked token is wrong. Walk the kept candidates in order, adding up their "
                       "probabilities, and pick the first one where the total passes U.", f"pick {pick}", lines[-1])
    # generate with sampling: must run, give tokens, and be the same for the same seed
    model = kit.model_path()
    prompt = b"Write one sentence about the sea:"
    args = ["generate", model, 12, "--temp", "0.8", "--top-k", "40", "--top-p", "0.95", "--min-p", "0.05"]
    a = llm.run(args + ["--seed", "7"], stdin=prompt, timeout=120).text().split()
    b = llm.run(args + ["--seed", "7"], stdin=prompt, timeout=120).text().split()
    if not a or a != b:
        raise Fail("`llm.exe generate` with --temp 0.8 and the same --seed 7, run twice, should give the same "
                   "tokens.", " ".join(a), " ".join(b))
    g1 = llm.run(["generate", model, 12, "--temp", "0"], stdin=prompt, timeout=120).text().split()
    g2 = llm.run(["generate", model, 12], stdin=prompt, timeout=120).text().split()
    if g1 != g2:
        raise Fail("`llm.exe generate` with --temp 0 must be greedy, the same as without sampling options.",
                   " ".join(g2), " ".join(g1))
    # The sampler must really sample: at a high temperature, the seed must change the text. A build that ignores
    # --temp (always greedy) or --seed (the same random numbers every time) gives one text here.
    hot = ["generate", model, 24, "--temp", "1.5"]
    texts = {tuple(llm.run(hot + ["--seed", str(s)], stdin=prompt, timeout=120).text().split()) for s in (1, 2, 3, 4)}
    if len(texts) < 2 or () in texts:
        raise Fail("`llm.exe generate` with --temp 1.5 gave the same tokens for four different --seed values. "
                   "Sampling picks tokens at random, and the seed must change those random numbers.",
                   "at least two different texts", " ".join(next(iter(texts))))
