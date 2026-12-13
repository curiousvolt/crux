"""Stage 6: share matvec between threads. Timed on one token's worth of the real model's matrices."""
import importlib.util
import struct
import os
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



def run(ctx):
    cores = kit.physical_cores()
    n = min(4, cores)
    if n < 2:
        raise RuntimeError("This computer reports one physical core, so a speed-up from threads cannot be measured. "
                           "This is a limit of the machine, not a problem with your code.")
    need = 1.5 if n >= 4 else 1.25
    timer = kit.TokenTimer(ctx)
    # One 3072 x 1024 matrix (3.3 MB, small enough to stay in the processor's cache), 100 times over. Streaming the
    # whole 640 MB model instead would measure memory speed: fast code already fills it with one or two threads.
    up = next(m for m in timer.matrices if m[1:] == (3072, 1024))
    timer.matrices = [up] * 100
    timer.run(n, repeats=1)  # warm up: read the model file into memory
    t1, first1, last1 = timer.run(1, repeats=3)
    tn, firstn, lastn = timer.run(n, repeats=5)
    for name, a, b in (("a 3072 x 1024 matrix from the model", first1, firstn),):
        if len(a) != len(b):
            raise Fail(f"matvec on {name} gave {len(b)} values with {n} threads and {len(a)} with 1.")
        for k, (x, y) in enumerate(zip(a, b)):
            if abs(x - y) > 1e-5 * max(1.0, abs(x)):
                raise Fail(f"matvec on {name} gives a different result with {n} threads than with 1, at row {k}. "
                           "Each thread must write only its own rows.", repr(x), repr(y))
    if os.environ.get("CRUX_SKIP_TIMING"):
        return
    speedup = t1 / tn
    msg = (f"100 matvec calls on a 3072 x 1024 matrix of the model: {t1 * 1000:.0f} ms with 1 "
           f"thread, {tn * 1000:.0f} ms with {n} threads: {speedup:.2f} times as fast.")
    print(msg, file=sys.stderr)
    if speedup < need:
        raise Fail(msg + f" With {n} threads it should be at least {need} times as fast. Are the threads really "
                   "running at the same time, and does each get an equal share of rows?",
                   f"at least {need}x", f"{speedup:.2f}x")
