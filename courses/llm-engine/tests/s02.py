"""Stage 2: rows of tensors as floats (`row MODEL TENSOR R`): f32, f16 and q8_0."""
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



def f16_bits(rng):
    """Half floats that cover the hard cases: zero, subnormal, normal, large, infinity, both signs."""
    special = [0x0000, 0x8000, 0x0001, 0x03FF, 0x8001, 0x0400, 0x3C00, 0xBC00, 0x7BFF, 0xFBFF, 0x7C00, 0xFC00,
               0x3555, 0x0200]
    return special + [rng.choice([rng.randrange(0x0000, 0x7C00), rng.randrange(0x8000, 0xFC00)])
                      for _ in range(64 - len(special))]


def toy(rng):
    w = G.Writer()
    w.add("general.architecture", G.STRING, "toy")
    halfs = f16_bits(rng)
    rng.shuffle(halfs)
    w.tensor("halfs", [32, 2], G.GGML_F16, struct.pack("<64H", *halfs))
    floats = [rng.uniform(-100, 100) for _ in range(96)] + [0.0, -0.0, 1e-30, -3.4e38]
    w.tensor("floats", [100], G.GGML_F32, struct.pack("<100f", *floats))
    blocks = bytearray()
    for b in range(3 * 4):  # 3 rows of 4 blocks
        d = rng.choice([0x0000, 0x2E66, 0x1400, 0x3C00, 0xA000, 0x0001])
        blocks += struct.pack("<H", d) + struct.pack("<32b", *[rng.randrange(-128, 128) for _ in range(32)])
    w.tensor("blocks", [128, 3], G.GGML_Q8_0, bytes(blocks))
    return w.to_bytes()


def same(a, b):
    if a == b:
        return True
    return a != a and b != b  # both NaN


def check(llm, info, path, name, row, shown):
    want = G.row_values(info, name, row)
    got = llm.run(["row", path, name, row], about=shown).lines()
    for k, w in enumerate(want):
        if k >= len(got):
            raise Fail(f"`llm.exe row {Path(path).name} {name} {row}`: your output has only {len(got)} values.",
                       f"{len(want)} values, one per line", f"{len(got)} lines")
        try:
            g = float(got[k])
        except ValueError:
            raise Fail(f"`llm.exe row {Path(path).name} {name} {row}`: line {k + 1} is not a number.",
                       G.fmt_float(w), got[k]) from None
        if not same(G.to_f32(g) if abs(g) <= 3.4028235e38 else g, w):
            raise Fail(f"`llm.exe row {Path(path).name} {name} {row}`: value {k + 1} of the row is wrong. "
                       f"It comes from {shown}.", G.fmt_float(w), got[k])
    if len(got) != len(want):
        raise Fail(f"`llm.exe row {Path(path).name} {name} {row}` printed too many values.",
                   f"{len(want)} lines", f"{len(got)} lines")


def run(ctx):
    llm = kit.compile_main(ctx)
    path = ctx.write("toy.gguf", toy(ctx.rng))
    info = G.read(path)
    check(llm, info, path, "floats", 0, "a 1-D f32 tensor")
    for r in (0, 1):
        check(llm, info, path, "halfs", r, "an f16 tensor with zeros, subnormals, infinities and both signs")
    for r in (0, 2):
        check(llm, info, path, "blocks", r, "a q8_0 tensor (each block: a half-float scale, then 32 signed bytes)")
    model = kit.model_path()
    info = G.read(model)
    picks = [("token_embd.weight", ctx.rng.randrange(151936)), ("output_norm.weight", 0),
             (f"blk.{ctx.rng.randrange(28)}.ffn_down.weight", ctx.rng.randrange(1024)),
             (f"blk.{ctx.rng.randrange(28)}.attn_q.weight", ctx.rng.randrange(2048)),
             (f"blk.{ctx.rng.randrange(28)}.attn_k_norm.weight", 0)]
    for name, row in picks:
        check(llm, info, model, name, row, "the real model")
