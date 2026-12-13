"""Checks tests/pretok.py against HF tokenizers' own Qwen pre-tokenizer on 20 000 random texts.
Run with the oracle venv (tokenizers installed). Last result: 0 differences."""
import random
import sys
from pathlib import Path

from tokenizers import Tokenizer

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))
import pretok  # noqa: E402

# HF gives pieces in GPT-2's byte-to-character form; this table turns them back into bytes.
KEEP = list(range(33, 127)) + list(range(0xA1, 0xAD)) + list(range(0xAE, 0x100))
DEC, extra = {}, 0
for b in range(256):
    if b in KEEP:
        DEC[chr(b)] = b
    else:
        DEC[chr(256 + extra)] = b
        extra += 1

pre = Tokenizer.from_pretrained("Qwen/Qwen3-0.6B").pre_tokenizer
rng = random.Random(1)
bad = 0
for _ in range(20000):
    text = pretok.random_text(rng)
    hf = [bytes(DEC[c] for c in p).decode("utf-8") for p, _ in pre.pre_tokenize_str(text)]
    if hf != pretok.split(text):
        bad += 1
        if bad <= 5:
            print("DIFF", repr(text), hf, pretok.split(text))
print("texts 20000, differences", bad)
