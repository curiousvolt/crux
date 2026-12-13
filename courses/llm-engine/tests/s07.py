"""Stage 7: 8-bit arithmetic with AVX2. One token's worth of matvec, timed next to llama.cpp's speed."""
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

import os  # noqa: E402

NEED = 0.5


def run(ctx):
    threads = min(8, kit.physical_cores())
    timer = kit.TokenTimer(ctx)
    timer.run(threads, repeats=1)  # warm up
    if os.environ.get("CRUX_SKIP_TIMING"):
        return
    kit.llama_bench(threads, 0, 16, reps=1)  # warm up llama.cpp too
    rows = []
    for k in range(5):  # alternate who goes first, so a busy moment of the machine hits both
        order = ["yours", "llama"] if k % 2 == 0 else ["llama", "yours"]
        got = {}
        for who in order:
            if who == "yours":
                got[who] = 1.0 / timer.run(threads, repeats=9)[0]
            else:
                got[who] = kit.llama_bench(threads, 0, 64, reps=3)
        rows.append(got)
        print(f"round {k + 1}: your matvec {got['yours']:.1f} tokens/s, llama.cpp {got['llama']:.1f} tokens/s",
              file=sys.stderr)
    ratios = sorted(r["yours"] / r["llama"] for r in rows)
    med = ratios[len(ratios) // 2]
    table = "; ".join(f"round {k + 1}: yours {r['yours']:.1f}, llama.cpp {r['llama']:.1f} tokens/s"
                      for k, r in enumerate(rows))
    if med < NEED:
        raise Fail(f"With {threads} threads, one token's worth of your matvec calls runs at {med:.2f} times "
                   f"llama.cpp's whole-token speed (median of 5 rounds). It should be at least {NEED}. {table}. "
                   "Round the input to 8 bits once per matvec and multiply 32 bytes at a time with AVX2.",
                   f"at least {NEED}", f"{med:.2f}")
    print(f"Passed at {med:.2f} times llama.cpp's speed. {table}", file=sys.stderr)
