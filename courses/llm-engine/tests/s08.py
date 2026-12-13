"""Stage 8: attention for one position over the key-value cache, with grouped key-value heads."""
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

BODY = r"""
int main() {
    int n_tokens, n_head, n_kv, hd;
    while (std::cin >> n_tokens >> n_head >> n_kv >> hd) {
        std::vector<float> q((std::size_t)n_head * hd), k((std::size_t)n_tokens * n_kv * hd),
            v((std::size_t)n_tokens * n_kv * hd), o((std::size_t)n_head * hd, 12345.0f);
        for (auto& x : q) std::cin >> x;
        for (auto& x : k) std::cin >> x;
        for (auto& x : v) std::cin >> x;
        llm::attention(o.data(), q.data(), k.data(), v.data(), n_tokens, n_head, n_kv, hd);
        out_floats(o.data(), (int)o.size());
    }
    return 0;
}
"""


def expected(q, k, v, T, H, KV, hd):
    out = []
    group = H // KV
    for h in range(H):
        kvh = h // group
        qh = q[h * hd:(h + 1) * hd]
        s = []
        for t in range(T):
            kt = k[t * KV * hd + kvh * hd: t * KV * hd + (kvh + 1) * hd]
            s.append(sum(a * b for a, b in zip(qh, kt)) / math.sqrt(hd))
        m = max(s)
        e = [math.exp(x - m) for x in s]
        tot = sum(e)
        for d in range(hd):
            out.append(sum(e[t] / tot * v[t * KV * hd + kvh * hd + d] for t in range(T)))
    return out


def run(ctx):
    rng = ctx.rng
    shapes = [(1, 1, 1, 4, 1.0, "one position, one head"), (5, 2, 2, 8, 1.0, "5 positions, 2 heads"),
              (7, 4, 2, 8, 1.0, "4 query heads sharing 2 key-value heads"),
              (12, 16, 8, 128, 1.0, "Qwen3-0.6B's shape: 16 query heads, 8 key-value heads, 128 per head"),
              (30, 6, 1, 16, 1.0, "6 query heads sharing a single key-value head"),
              (9, 4, 4, 32, 30.0, "large scores, where exp() overflows unless you subtract the largest score")]
    rng.shuffle(shapes)
    text, cases = [], []
    for T, H, KV, hd, scale, what in shapes:
        q = [G.to_f32(rng.gauss(0, scale)) for _ in range(H * hd)]
        k = [G.to_f32(rng.gauss(0, 1)) for _ in range(T * KV * hd)]
        v = [G.to_f32(rng.gauss(0, 1)) for _ in range(T * KV * hd)]
        text.append(f"{T} {H} {KV} {hd} " + " ".join(repr(x) for x in q + k + v))
        cases.append((what, T, H, KV, hd, expected(q, k, v, T, H, KV, hd)))
    lines = kit.run_harness(ctx, BODY, "\n".join(text) + "\n", "attention")
    for idx, (what, T, H, KV, hd, want) in enumerate(cases):
        call = f"attention(out, q, k_cache, v_cache, n_tokens={T}, n_head={H}, n_kv_head={KV}, head_dim={hd})"
        if idx >= len(lines):
            raise Fail(f"The test program printed nothing for {call} ({what}).")
        try:
            got = [float(x) for x in lines[idx].split()]
        except ValueError:
            raise Fail(f"{call} ({what}) gave something that is not numbers.", None, lines[idx][:300]) from None
        for j, (g, w) in enumerate(zip(got, want)):
            if not abs(g - w) <= 2e-4:
                h, d = divmod(j, hd)
                raise Fail(f"{call} ({what}): head {h}, element {d} of the output is wrong. Head {h} should use "
                           f"key-value head {h // (H // KV)}.", repr(w), repr(g))
        if len(got) != len(want):
            raise Fail(f"{call} ({what}) printed {len(got)} values.", f"{len(want)} values", f"{len(got)}")
