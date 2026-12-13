"""An exact (float64) Qwen3 forward pass over the GGUF weights, written independently of the C++ reference.

Used once to record the expected hidden states and logits that the tests compare with. Needs NumPy (run with
the oracle venv). Its own check is against HF Transformers on the original bf16 weights (record_hf.py).

    python exact.py MODEL.gguf IDS...      prints the top 5 logits at each position
"""
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))
import gguf  # noqa: E402


def tensor(info, name):
    t = next(t for t in info["tensors"] if t["name"] == name)
    data = info["data"]
    n = 1
    for d in t["dims"]:
        n *= d
    raw = np.frombuffer(data, dtype=np.uint8, count=t["nbytes"], offset=t["abs"])
    if t["type"] == gguf.GGML_F32:
        v = raw.view(np.float32).astype(np.float64)
    elif t["type"] == gguf.GGML_Q8_0:
        blocks = raw.reshape(-1, 34)
        d = blocks[:, :2].copy().view(np.float16).astype(np.float64)
        q = blocks[:, 2:].copy().view(np.int8).astype(np.float64)
        v = (d * q).reshape(-1)
    else:
        raise ValueError(t["type"])
    shape = list(reversed(t["dims"]))  # rows first
    return v.reshape(shape)


class Exact:
    def __init__(self, path):
        self.info = gguf.read(path)
        kv = gguf.kv_dict(self.info)
        self.L = kv["qwen3.block_count"]
        self.H = kv["qwen3.attention.head_count"]
        self.KV = kv["qwen3.attention.head_count_kv"]
        self.hd = kv["qwen3.attention.key_length"]
        self.eps = kv["qwen3.attention.layer_norm_rms_epsilon"]
        self.theta = kv["qwen3.rope.freq_base"]
        self.embed = tensor(self.info, "token_embd.weight")
        self.out_norm = tensor(self.info, "output_norm.weight")
        self.layers = []
        for l in range(self.L):
            g = lambda n: tensor(self.info, f"blk.{l}.{n}.weight")
            self.layers.append({n: g(n) for n in ["attn_q", "attn_k", "attn_v", "attn_output", "ffn_gate", "ffn_up",
                                                   "ffn_down", "attn_norm", "ffn_norm", "attn_q_norm", "attn_k_norm"]})

    def rms(self, x, w):
        return x / np.sqrt((x * x).mean(-1, keepdims=True) + self.eps) * w

    def rope(self, x, pos):  # x: (T, heads, hd)
        half = self.hd // 2
        freq = self.theta ** (-2.0 * np.arange(half) / self.hd)
        ang = pos[:, None] * freq[None, :]
        c, s = np.cos(ang)[:, None, :], np.sin(ang)[:, None, :]
        a, b = x[..., :half], x[..., half:]
        return np.concatenate([a * c - b * s, a * s + b * c], -1)

    def forward(self, ids, layers=None):
        """Returns (hidden after `layers` layers for every position, logits for every position or None)."""
        T = len(ids)
        x = self.embed[ids]
        pos = np.arange(T, dtype=np.float64)
        mask = np.triu(np.full((T, T), -np.inf), 1)
        n = self.L if layers is None else layers
        for l in range(n):
            W = self.layers[l]
            h = self.rms(x, W["attn_norm"])
            q = (h @ W["attn_q"].T).reshape(T, self.H, self.hd)
            k = (h @ W["attn_k"].T).reshape(T, self.KV, self.hd)
            v = (h @ W["attn_v"].T).reshape(T, self.KV, self.hd)
            q = self.rope(self.rms(q, W["attn_q_norm"]), pos)
            k = self.rope(self.rms(k, W["attn_k_norm"]), pos)
            rep = self.H // self.KV
            k = np.repeat(k, rep, axis=1)
            v = np.repeat(v, rep, axis=1)
            att = np.einsum("thd,shd->hts", q, k) / np.sqrt(self.hd) + mask
            att = np.exp(att - att.max(-1, keepdims=True))
            att /= att.sum(-1, keepdims=True)
            o = np.einsum("hts,shd->thd", att, v).reshape(T, -1)
            x = x + o @ W["attn_output"].T
            h = self.rms(x, W["ffn_norm"])
            g = h @ W["ffn_gate"].T
            u = h @ W["ffn_up"].T
            x = x + (g / (1 + np.exp(-g)) * u) @ W["ffn_down"].T
        if layers is not None:
            return x, None
        return x, self.rms(x, self.out_norm) @ self.embed.T


if __name__ == "__main__":
    e = Exact(sys.argv[1])
    ids = [int(a) for a in sys.argv[2:]]
    _, logits = e.forward(ids)
    for row in logits:
        top = np.argsort(-row)[:5]
        print(" ".join(f"{i} {row[i]:.4f}" for i in top))
