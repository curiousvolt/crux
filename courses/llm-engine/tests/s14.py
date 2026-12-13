"""Stage 14: process the prompt in one batch, then measure decode and prefill against llama.cpp (`bench MODEL`)."""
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

NEED = {"decode": 0.4, "prefill": 0.2}


def bench(llm, model, threads):
    out = llm.run(["bench", model, "--threads", threads], timeout=300).lines()
    vals = {}
    for line in out:
        p = line.split()
        if len(p) == 2 and p[0] in ("prefill_tok_s", "decode_tok_s"):
            try:
                vals[p[0]] = float(p[1])
            except ValueError:
                pass
    if set(vals) != {"prefill_tok_s", "decode_tok_s"} or min(vals.values()) <= 0:
        raise Fail("`llm.exe bench MODEL` should print `prefill_tok_s X` and `decode_tok_s Y` with positive numbers.",
                   "prefill_tok_s 123.4\ndecode_tok_s 45.6", kit.clip("\n".join(out)))
    return vals["prefill_tok_s"], vals["decode_tok_s"]


def run(ctx):
    llm = kit.compile_main(ctx)
    model = kit.model_path()
    threads = min(8, kit.physical_cores())
    bench(llm, model, threads)  # warm up, and check the format
    if os.environ.get("CRUX_SKIP_TIMING"):
        return
    kit.llama_bench(threads, 16, 16, reps=1)
    rows = []
    for k in range(5):
        order = ["yours", "llama"] if k % 2 == 0 else ["llama", "yours"]
        r = {}
        for who in order:
            if who == "yours":
                r["yours_prefill"], r["yours_decode"] = bench(llm, model, threads)
            else:
                r["llama_prefill"] = kit.llama_bench(threads, 128, 0, reps=2)
                r["llama_decode"] = kit.llama_bench(threads, 0, 64, reps=2)
        rows.append(r)
        print(f"round {k + 1}: prefill yours {r['yours_prefill']:.1f}, llama.cpp {r['llama_prefill']:.1f}; "
              f"decode yours {r['yours_decode']:.1f}, llama.cpp {r['llama_decode']:.1f} tokens/s", file=sys.stderr)
    table = "; ".join(f"round {k + 1}: prefill {r['yours_prefill']:.0f} vs {r['llama_prefill']:.0f}, decode "
                      f"{r['yours_decode']:.1f} vs {r['llama_decode']:.1f}" for k, r in enumerate(rows))
    for what in ("decode", "prefill"):
        ratios = sorted(r[f"yours_{what}"] / r[f"llama_{what}"] for r in rows)
        med = ratios[len(ratios) // 2]
        print(f"{what}: median {med:.2f} times llama.cpp", file=sys.stderr)
        if med < NEED[what]:
            advice = ("Run the whole prompt through each matrix at once (a matrix-matrix product), so each weight "
                      "row is read once for many tokens." if what == "prefill" else
                      "Look for work done per token outside matvec: allocations, attention, the output layer.")
            raise Fail(f"With {threads} threads your {what} speed is {med:.2f} times llama.cpp's (median of 5 "
                       f"rounds, tokens per second, yours vs llama.cpp: {table}). It should be at least "
                       f"{NEED[what]}. {advice}", f"at least {NEED[what]}", f"{med:.2f}")
    # The same in a form that does not depend on the machine: batching must make prefill clearly faster than
    # your own decode. One token at a time gives about 1.1 times; the reference about 2.2.
    own = sorted(r["yours_prefill"] / r["yours_decode"] for r in rows)[len(rows) // 2]
    print(f"prefill: median {own:.2f} times your own decode speed", file=sys.stderr)
    if own < 1.5:
        raise Fail(f"Your prefill is only {own:.2f} times as fast as your own decode (median of 5 rounds: {table}). "
                   "It should be at least 1.5 times: a 128-token prompt in one batch reads each weight row once for "
                   "many tokens, while decode reads it once per token. Is the prompt really run as one batch?",
                   "at least 1.5", f"{own:.2f}")
