"""Checks exact.py (the GGUF's 8-bit weights, float64) against HF Transformers running the original bf16
weights of Qwen/Qwen3-0.6B (revision c1899de2, computed in float32). The two differ by the 8-bit rounding of
the weights, so they should agree closely but not exactly. Writes hf_check.txt. Run with the oracle venv."""
import sys
from pathlib import Path

import numpy as np
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

from exact import Exact

REV = "c1899de289a04d12100db370d81485cdf75e47ca"
GGUF = Path.home() / ".crux" / "vendor" / "Qwen3-0.6B-Q8_0.gguf"
PROMPTS = ["The capital of France is Paris. It is known for", "def fibonacci(n):\n    if n < 2:",
           "<|im_start|>user\nWrite a haiku about rain.<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n",
           "Once upon a time, in a small village by the sea, there lived", "1, 1, 2, 3, 5, 8, 13,"]

tok = AutoTokenizer.from_pretrained("Qwen/Qwen3-0.6B", revision=REV)
hf = AutoModelForCausalLM.from_pretrained("Qwen/Qwen3-0.6B", revision=REV, torch_dtype=torch.float32)
hf.eval()
ex = Exact(str(GGUF))
lines = [f"HF Transformers {__import__('transformers').__version__}, torch {torch.__version__}, Qwen/Qwen3-0.6B @ {REV[:8]}",
         "prompt | tokens | hidden rel. diff (last layer) | top-1 agreement | median |logit gap diff| (top 5)"]
for p in PROMPTS:
    ids = tok(p)["input_ids"]
    with torch.no_grad():
        out = hf(torch.tensor([ids]), output_hidden_states=True)
    hf_logits = out.logits[0].double().numpy()
    hf_hidden = out.hidden_states[-2][0].double().numpy()  # before the last layer's output norm: layer 27 output
    x27, _ = ex.forward(ids, layers=27)
    _, ex_logits = ex.forward(ids)
    rel = np.linalg.norm(x27 - hf_hidden, axis=1) / np.linalg.norm(hf_hidden, axis=1)
    agree = np.mean(hf_logits.argmax(1) == ex_logits.argmax(1))
    diffs = []
    for t in range(len(ids)):
        top = np.argsort(-hf_logits[t])[:5]
        diffs += list(np.abs((hf_logits[t][top] - hf_logits[t][top[0]]) - (ex_logits[t][top] - ex_logits[t][top[0]])))
    lines.append(f"{p[:30]!r} | {len(ids)} | median {np.median(rel):.4f} max {rel.max():.4f} | {agree:.2f} | "
                 f"{np.median(diffs):.3f} (max {np.max(diffs):.3f})")
    print(lines[-1])
Path(__file__).with_name("hf_check.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
