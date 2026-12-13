"""Stage 4: byte-level BPE (`tokenize MODEL`, `detokenize MODEL`), compared live with llama.cpp's tokenizer."""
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
    "Hello, world!", "The quick brown fox jumps over the lazy dog.", "I'm here, aren't I?",
    "def add(a, b):\n    return a + b\n", "   \n\n  spaces and   blank lines\n",
    "1234567890 3.14159 1e-9", "你好，世界！ こんにちは",
    "naïve café über", "\U0001F600 \U0001F680❤️", "antidisestablishmentarianism",
    "<|im_start|>user\nHi there<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n",
    "text<|endoftext|>more text", "<|im_start <|im_end|", "",
]


def show(ids):
    return " ".join(map(str, ids)) + f"   ({kit.clip(repr(kit.decode(ids)), 300)})"


def check(llm, model, text, ctx, shown):
    data = text.encode("utf-8")
    want = kit.llama_tokenize(data, ctx.tmp)
    line = llm.run(["tokenize", model], stdin=data, about=shown).lines()
    try:
        got = [int(x) for x in " ".join(line).split()]
    except ValueError:
        raise Fail(f"`llm.exe tokenize` on {shown} did not print token ids.", "ids separated by spaces",
                   kit.clip(" ".join(line))) from None
    if got != want:
        raise Fail(f"`llm.exe tokenize` on {shown} gives different tokens from llama.cpp's tokenizer "
                   "(llama-tokenize, same model file).", show(want), show(got))
    back = llm.run(["detokenize", model], stdin=" ".join(map(str, got)).encode(), about=shown).stdout
    if back != data:
        raise Fail(f"`llm.exe detokenize` of the tokens of {shown} does not give the text back.",
                   kit.clip(repr(data), 600), kit.clip(repr(back), 600))


def run(ctx):
    llm = kit.compile_main(ctx)
    model = kit.model_path()
    for text in FIXED:
        check(llm, model, text, ctx, f"the text {text!r}")
    for _ in range(12):
        text = P.random_text(ctx.rng)
        check(llm, model, text, ctx, f"a random text {text!r}")
    ids = [ctx.rng.randrange(151643) for _ in range(40)] + [151644, 151645, 151667]
    want = kit.decode(ids).encode("utf-8")
    back = llm.run(["detokenize", model], stdin=" ".join(map(str, ids)).encode(), about="random token ids").stdout
    # Random ids can cut a character in half, so compare as bytes decoded the same forgiving way.
    if back.decode("utf-8", "replace").encode("utf-8") != want:
        raise Fail("`llm.exe detokenize` of random token ids (ids: " + " ".join(map(str, ids)) + ") gives "
                   "different bytes from the vocabulary.", kit.clip(repr(want), 800), kit.clip(repr(back), 800))
