"""Stage 3: split text into pre-tokenizer pieces (`split`, text on stdin)."""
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

P = kit._load("llm_pretok", "pretok.py")

FIXED = [
    "Hello, world!", "I'm sure they'll say we've done it, DON'T you?", "   leading spaces", "trailing spaces   ",
    "a  b   c", "line one\nline two\r\n\r\nline three", "tabs\tand\t\tmore", "x = 12345 + 3.14",
    "你好，世界！", "café naïve", "emoji \U0001F600\U0001F600 ok", "  \n  \n  x",
    "end with newline\n", "'quoted' 's", "a b　c", "...!!!???", "\n", " ", "",
]


def check(llm, text, shown):
    data = text.encode("utf-8")
    want = [p.encode("utf-8").hex() for p in P.split(text)]
    got = llm.run(["split"], stdin=data, about=shown).lines()
    if got != want:
        pieces = lambda hexes: " | ".join(repr(bytes.fromhex(h).decode("utf-8", "replace")) if all(
            c in "0123456789abcdef" for c in h) and len(h) % 2 == 0 else repr(h) for h in hexes)
        k = next((i for i in range(max(len(got), len(want))) if i >= len(got) or i >= len(want) or got[i] != want[i]))
        raise Fail(f"`llm.exe split` on the text {kit.clip(repr(text), 200)}: piece {k + 1} is wrong. "
                   "(Pieces are shown decoded here; your program prints them as hex.)",
                   kit.clip(pieces(want), 1500), kit.clip(pieces(got), 1500))


def run(ctx):
    llm = kit.compile_main(ctx)
    for text in FIXED:
        check(llm, text, f"the text {text!r}")
    for _ in range(25):
        text = P.random_text(ctx.rng)
        check(llm, text, f"a random text {text!r}")
