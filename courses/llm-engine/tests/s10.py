"""Stage 10: the logits at every position (`logits MODEL K`), compared with an exact float64 computation."""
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


TOL = 1.0  # 8-bit rounding of the inputs moves a logit gap by about 0.1, and up to 0.7 on these sequences


def run(ctx):
    llm = kit.compile_main(ctx)
    model = kit.model_path()
    for seq in kit.golden("forward.json")["sequences"]:
        ids = seq["ids"]
        shown = f"`llm.exe logits MODEL 20` with the {len(ids)} tokens of {kit.clip(repr(seq['text']), 120)}"
        out = llm.run(["logits", model, 20], stdin=" ".join(map(str, ids)).encode(), timeout=120).lines()
        if len(out) != len(ids):
            raise Fail(f"{shown}: there should be one line per position.", f"{len(ids)} lines", f"{len(out)} lines")
        for t, (line, want) in enumerate(zip(out, seq["top"])):
            where = f"{shown}, position {t + 1} (after {kit.clip(repr(kit.decode(ids[:t + 1])), 160)})"
            try:
                nums = line.split()
                got = {int(nums[j]): float(nums[j + 1]) for j in range(0, len(nums) - 1, 2)}
                first = int(nums[0])
            except (ValueError, IndexError):
                raise Fail(f"{where}: the line is not `id logit id logit ...`.", None, kit.clip(line)) from None
            if len(got) < 5:
                raise Fail(f"{where}: fewer than 5 pairs on the line.", "20 pairs", kit.clip(line))
            exact_top, exact_second = want[0], want[1]
            if exact_top[1] - exact_second[1] > TOL and first != exact_top[0]:
                raise Fail(f"{where}: your most likely next token is not the exact one, and the exact top two are "
                           f"{exact_top[1] - exact_second[1]:.2f} apart, so this is not rounding.",
                           f"{exact_top[0]} ({kit.decode([exact_top[0]])!r}) with logit {exact_top[1]}",
                           f"{first} ({kit.decode([first])!r}) with logit {got[first]}")
            if t == 0:
                continue  # the first position has huge activations: 8-bit rounding moves its logits a lot (see lesson)
            for tok, logit in want:
                if tok not in got:
                    if exact_top[1] - logit < 3 * TOL:
                        raise Fail(f"{where}: token {tok} ({kit.decode([tok])!r}) is in the exact top 5 but not in "
                                   "your top 20.", f"{tok} with logit {logit}", kit.clip(line))
                    continue
                mine = got[tok] - got[first]
                exact = logit - (want[0][1] if first == want[0][0] else dict(want).get(first, want[0][1]))
                if first not in dict(want):
                    exact = logit - exact_top[1]
                    mine = got[tok] - max(got.values())
                if abs(mine - exact) > TOL + 0.05 * abs(exact):
                    raise Fail(f"{where}: the logit of token {tok} ({kit.decode([tok])!r}) relative to the top one "
                               f"is {mine:.3f}, the exact value is {exact:.3f}. Allowed difference {TOL + 0.05 * abs(exact):.2f}.",
                               " ".join(f"{a} {b}" for a, b in want), kit.clip(line, 400))
