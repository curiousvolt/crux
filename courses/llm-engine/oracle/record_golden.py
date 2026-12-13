"""Writes tests/golden/forward.json from exact.py: for each token sequence, the last position's hidden state
after 0, 1, 2, 14 and 28 layers, and the top 5 logits at every position. Run with the oracle venv."""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

from exact import Exact

GGUF = Path.home() / ".crux" / "vendor" / "Qwen3-0.6B-Q8_0.gguf"
EXE = Path(__file__).resolve().parent.parent / "reference" / ".build" / "llm.exe"
TEXTS = [
    "The capital of France is Paris. It is known for",
    "def fibonacci(n):\n    if n < 2:\n        return n\n    return",
    "<|im_start|>user\nWrite a haiku about rain.<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n",
    "1, 1, 2, 3, 5, 8, 13, 21, 34, 55, 89, 144, 233, 377, 610, 987, 1597, 2584, 4181, 6765, 10946,"
    " 17711, 28657, 46368, 75025, 121393, 196418, 317811,",
    "Water boils at 100 degrees Celsius at sea level. At higher altitudes, the air pressure is lower, so",
    "你好，世界！Bonjour le monde! Hola mundo!",
]
LAYERS = [0, 1, 2, 14, 28]
ex = Exact(str(GGUF))
out = {"model": "Qwen3-0.6B-Q8_0.gguf", "made_by": "oracle/exact.py (float64)", "sequences": []}
for text in TEXTS:
    ids = [int(x) for x in subprocess.run([str(EXE), "tokenize", str(GGUF)], input=text.encode(),
                                          capture_output=True, check=True).stdout.split()]
    seq = {"text": text, "ids": ids, "hidden": {}, "top": []}
    for L in LAYERS:
        x, _ = ex.forward(ids, layers=L)
        seq["hidden"][str(L)] = [float(f"{v:.6g}") for v in x[-1]]
    _, logits = ex.forward(ids)
    for row in logits:
        top = np.argsort(-row)[:5]
        seq["top"].append([[int(i), round(float(row[i]), 4)] for i in top])
    out["sequences"].append(seq)
    print(len(ids), "tokens:", ascii(text[:40]))
folder = Path(__file__).resolve().parent.parent / "tests" / "golden"
folder.mkdir(exist_ok=True)
(folder / "forward.json").write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
