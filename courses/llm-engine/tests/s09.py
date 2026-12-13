"""Stage 9: hidden states after L layers (`hidden MODEL L`), compared with an exact float64 computation."""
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

LIMIT = {0: 0.002, 1: 0.06, 2: 0.06, 14: 0.06, 28: 0.06}
WHAT = {0: "the embedding row (no layers yet)", 1: "after layer 1", 2: "after layers 1 and 2",
        14: "after 14 of the 28 layers", 28: "after all 28 layers"}


def run(ctx):
    llm = kit.compile_main(ctx)
    model = kit.model_path()
    seqs = kit.golden("forward.json")["sequences"]
    picked = [seqs[0]] + ctx.rng.sample(seqs[1:], 2)
    for seq in picked:
        for L in (0, 1, 2, 14, 28):
            want = seq["hidden"][str(L)]
            shown = f"`llm.exe hidden MODEL {L}` with the {len(seq['ids'])} tokens of {kit.clip(repr(seq['text']), 120)}"
            out = llm.run(["hidden", model, L], stdin=" ".join(map(str, seq["ids"])).encode(), timeout=120,
                          about=f"the token ids {' '.join(map(str, seq['ids'][:30]))}...").lines()
            try:
                got = [float(x) for x in out]
            except ValueError:
                raise Fail(f"{shown}: the output is not one number per line.", "1024 numbers",
                           kit.clip("\n".join(out[:5]))) from None
            if len(got) != len(want):
                raise Fail(f"{shown}: wrong number of values.", f"{len(want)} (the hidden size)", str(len(got)))
            diff = math.sqrt(sum((g - w) ** 2 for g, w in zip(got, want)))
            norm = math.sqrt(sum(w * w for w in want))
            rel = diff / norm
            if not rel <= LIMIT[L]:
                worst = max(range(len(want)), key=lambda k: abs(got[k] - want[k]))
                raise Fail(f"{shown}: the hidden state of the last position {WHAT[L]} is too far from the exact "
                           f"one. Relative difference {rel:.4f} (the size of your vector minus the exact one, divided "
                           f"by the size of the exact one); allowed {LIMIT[L]}. Rounding inputs to 8 bits gives about "
                           "0.02; a bug usually gives 0.3 or more.",
                           f"first values {', '.join(f'{v:.4g}' for v in want[:6])}; element {worst} = {want[worst]:.5g}",
                           f"first values {', '.join(f'{v:.4g}' for v in got[:6])}; element {worst} = {got[worst]:.5g}")
            print(f"{len(seq['ids'])} tokens, L={L}: relative difference {rel:.4f}", file=__import__('sys').stderr)
