"""Stage 1: read a GGUF file's header (`info MODEL`)."""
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


def synthetic(G, rng, alignment):
    """A small GGUF file with every kind of value and a few tensors. Returns (bytes, description)."""
    w = G.Writer(alignment=alignment)
    w.add("general.architecture", G.STRING, "toy")
    if alignment != 32:
        w.add("general.alignment", G.U32, alignment)
    w.add("toy.u8", G.U8, rng.randrange(256))
    w.add("toy.i8", G.I8, rng.randrange(-128, 128))
    w.add("toy.u16", G.U16, rng.randrange(65536))
    w.add("toy.i16", G.I16, rng.randrange(-32768, 32768))
    w.add("toy.u32", G.U32, rng.randrange(2 ** 32))
    w.add("toy.i32", G.I32, rng.randrange(-2 ** 31, 2 ** 31))
    w.add("toy.u64", G.U64, rng.randrange(2 ** 64))
    w.add("toy.big", G.U64, 2 ** 64 - rng.randrange(1, 1000))  # above 2^63: wrong if read as signed
    w.add("toy.negative", G.I64, -rng.randrange(1, 2 ** 40))
    w.add("toy.i64", G.I64, rng.randrange(-2 ** 63, 2 ** 63))
    f32 = struct.unpack("<f", struct.pack("<f", rng.uniform(-1e6, 1e6)))[0]
    w.add("toy.f32", G.F32, f32)
    w.add("toy.f64", G.F64, rng.uniform(-1e-3, 1e-3))
    w.add("toy.yes", G.BOOL, True)
    w.add("toy.no", G.BOOL, False)
    w.add("toy.text", G.STRING, "two\nlines\twith a tab, a \\ and \r too")
    w.add("toy.empty", G.STRING, "")
    w.add("toy.unicode", G.STRING, "café 你好")
    w.add("toy.words", G.ARRAY, (G.STRING, ["a", "bb", "", "c d"]))
    w.add("toy.numbers", G.ARRAY, (G.I32, [rng.randrange(-1000, 1000) for _ in range(rng.randrange(1, 9))]))
    w.add("toy.nothing", G.ARRAY, (G.F32, []))
    w.add("toy.nested", G.ARRAY, (G.ARRAY, [(G.U8, [1, 2, 3]), (G.STRING, ["x"])]))
    for k in range(rng.randrange(2, 5)):
        kind = rng.choice([G.GGML_F32, G.GGML_F16, G.GGML_Q8_0])
        row = 32 * rng.randrange(1, 4)
        dims = [row] + [rng.randrange(1, 4) for _ in range(rng.randrange(0, 3))]
        n = 1
        for d in dims:
            n *= d
        per, size = G.GGML_BLOCK[kind]
        w.tensor(f"t{k}.weight", dims, kind, bytes(rng.randrange(256) for _ in range(n // per * size)))
    return w.to_bytes()


def check(llm, G, path, shown):
    expected = [line.rstrip() for line in G.info_lines(G.read(path))]
    got = llm.run(["info", path], about=shown).lines()
    for k, want in enumerate(expected):
        have = got[k] if k < len(got) else "(nothing: your output ended)"
        if have != want:
            raise Fail(f"`llm.exe info` on {shown}: line {k + 1} is wrong.", want, have)
    if len(got) > len(expected):
        raise Fail(f"`llm.exe info` on {shown} printed more lines than expected.",
                   f"{len(expected)} lines", f"{len(got)} lines; line {len(expected) + 1} is {got[len(expected)]!r}")


def run(ctx):
    llm = kit.compile_main(ctx)
    for k, alignment in enumerate([32, ctx.rng.choice([8, 64]), 256]):
        path = ctx.write(f"toy{k}.gguf", synthetic(G, ctx.rng, alignment))
        check(llm, G, path, f"a small test file (toy{k}.gguf, alignment {alignment})")
    check(llm, G, kit.model_path(), "the real model, Qwen3-0.6B-Q8_0.gguf")
