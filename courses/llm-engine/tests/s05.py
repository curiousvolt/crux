"""Stage 5: the small pieces, called directly from a test program that includes llm.hpp."""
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
    std::string cmd;
    while (std::cin >> cmd) {
        if (cmd == "half") { unsigned h; std::cin >> h; float v = llm::half_to_float((std::uint16_t)h); out_floats(&v, 1); }
        else if (cmd == "silu") { float x; std::cin >> x; float v = llm::silu(x); out_floats(&v, 1); }
        else if (cmd == "rmsnorm" || cmd == "rmsnorm_in_place") {
            int n; float eps; std::cin >> n >> eps;
            std::vector<float> x(n), w(n), o(n);
            for (auto& v : x) std::cin >> v;
            for (auto& v : w) std::cin >> v;
            if (cmd == "rmsnorm") { llm::rmsnorm(o.data(), x.data(), w.data(), n, eps); out_floats(o.data(), n); }
            else { llm::rmsnorm(x.data(), x.data(), w.data(), n, eps); out_floats(x.data(), n); }
        } else if (cmd == "softmax") {
            int n; std::cin >> n; std::vector<float> x(n); for (auto& v : x) std::cin >> v;
            llm::softmax(x.data(), n); out_floats(x.data(), n);
        } else if (cmd == "rope") {
            int hd, pos; float theta; std::cin >> hd >> pos >> theta;
            std::vector<float> x(hd); for (auto& v : x) std::cin >> v;
            llm::rope(x.data(), hd, pos, theta); out_floats(x.data(), hd);
        } else if (cmd == "matvec") {
            int rows, cols; std::cin >> rows >> cols;
            std::vector<llm::BlockQ8_0> w((std::size_t)rows * cols / 32);
            for (auto& b : w) { unsigned d; std::cin >> d; b.d = (std::uint16_t)d;
                for (int k = 0; k < 32; ++k) { int q; std::cin >> q; b.qs[k] = (std::int8_t)q; } }
            std::vector<float> x(cols), o(rows); for (auto& v : x) std::cin >> v;
            llm::matvec(o.data(), w.data(), x.data(), rows, cols); out_floats(o.data(), rows);
        }
    }
    return 0;
}
"""


def f32(x):
    return G.to_f32(x)


def fmt(v):
    return " ".join(repr(float(f32(x))) for x in v)


class Case:
    def __init__(self, line, check, what):
        self.line, self.check, self.what = line, check, what


def close(got, want, tol, what):
    if len(got) != len(want):
        return f"{len(got)} numbers instead of {len(want)}"
    for k, (g, w) in enumerate(zip(got, want)):
        if not abs(g - w) <= tol(k):
            return f"element {k}: {g!r}, expected {w!r} (allowed difference {tol(k):.3g})"
    return None


def cases(rng):
    out = []
    # half floats: the interesting bit patterns, then random ones
    for h in [0x0000, 0x8000, 0x0001, 0x03FF, 0x0400, 0x3C00, 0xC000, 0x7BFF, 0x7C00, 0xFC00, 0x3555] + \
            [rng.randrange(0x7C00) | rng.choice([0, 0x8000]) for _ in range(20)]:
        want = G.f16_to_float(h)
        out.append(Case(f"half {h}", lambda g, w=want: None if [f32(v) for v in g] == [w] else f"{g}, expected {w!r}",
                        f"half_to_float(0x{h:04X})"))
    for x in [0.0, 1.0, -1.0, 3.5, -7.25, 20.0, -20.0, -100.0, 0.001]:
        want = x / (1 + math.exp(-x))
        out.append(Case(f"silu {x!r}", lambda g, w=want: close(g, [w], lambda k: 1e-6 + 1e-5 * abs(w), "silu"),
                        f"silu({x})"))
    for n, eps, scale in [(8, 1e-6, 1.0), (1024, 1e-6, 50.0), (128, 1e-5, 0.01), (64, 1e-6, 1e-4)]:
        x = [f32(rng.gauss(0, scale)) for _ in range(n)]
        w = [f32(rng.uniform(-2, 2)) for _ in range(n)]
        r = 1 / math.sqrt(sum(v * v for v in x) / n + eps)
        want = [v * r * ww for v, ww in zip(x, w)]
        top = max(abs(v) for v in want)
        for cmd in ("rmsnorm", "rmsnorm_in_place"):
            out.append(Case(f"{cmd} {n} {eps!r} {fmt(x)} {fmt(w)}",
                            lambda g, want=want, top=top: close(g, want, lambda k: 1e-4 * top, "rmsnorm"),
                            f"rmsnorm on {n} values of size about {scale}, eps {eps}"
                            + (" with out == x" if cmd != "rmsnorm" else "")))
    for n, lo, hi in [(1, 0, 1), (5, -3, 3), (300, -10, 10), (16, 990, 1010), (16, -1010, -990)]:
        x = [f32(rng.uniform(lo, hi)) for _ in range(n)]
        m = max(x)
        e = [math.exp(v - m) for v in x]
        want = [v / sum(e) for v in e]
        out.append(Case(f"softmax {n} {fmt(x)}", lambda g, want=want: close(g, want, lambda k: 1e-6, "softmax"),
                        f"softmax of {n} values between {lo} and {hi}"))
    for hd, pos, theta in [(8, 0, 10000.0), (8, 1, 10000.0), (128, 7, 1e6), (128, 1000, 1e6), (64, 4000, 1e6)]:
        x = [f32(rng.gauss(0, 1)) for _ in range(hd)]
        half = hd // 2
        want = list(x)
        for k in range(half):
            a = pos * theta ** (-2.0 * k / hd)
            want[k] = x[k] * math.cos(a) - x[k + half] * math.sin(a)
            want[k + half] = x[k] * math.sin(a) + x[k + half] * math.cos(a)
        out.append(Case(f"rope {hd} {pos} {theta!r} {fmt(x)}",
                        lambda g, want=want: close(g, want, lambda k: 2e-3, "rope"),
                        f"rope with head_dim {hd}, position {pos}, theta {theta:g}"))
    for rows, cols in [(1, 32), (3, 64), (17, 256), (64, 1024), (5, 3072)]:
        blocks, w = [], []
        for _ in range(rows * cols // 32):
            d = rng.choice([0x1400, 0x2000, 0x2E66, 0x0000, 0x9400])
            qs = [rng.randrange(-128, 128) for _ in range(32)]
            blocks.append(f"{d} " + " ".join(map(str, qs)))
            w.append([f32(G.f16_to_float(d) * q) for q in qs])
        x = [f32(rng.gauss(0, 1) * rng.choice([1, 1, 10, 0.01])) for _ in range(cols)]
        nb = cols // 32
        want, tols = [], []
        for r in range(rows):
            s, bound = 0.0, 0.0
            for b in range(nb):
                wb, xb = w[r * nb + b], x[b * 32:(b + 1) * 32]
                s += sum(p * q for p, q in zip(wb, xb))
                amax = max(abs(v) for v in xb)
                bound += amax * (1 / 254 + 1 / 1000) * sum(abs(p) for p in wb)
            mag = sum(abs(p * q) for b in range(nb) for p, q in zip(w[r * nb + b], x[b * 32:(b + 1) * 32]))
            want.append(s)
            tols.append(bound + 1e-5 * mag + 1e-6)
        out.append(Case(f"matvec {rows} {cols} " + " ".join(blocks) + " " + fmt(x),
                        lambda g, want=want, tols=tols: close(g, want, lambda k: tols[k], "matvec"),
                        f"matvec with {rows} rows and {cols} columns (8-bit rounding of x is allowed)"))
    return out


def run(ctx):
    cs = cases(ctx.rng)
    lines = kit.run_harness(ctx, BODY, "\n".join(c.line for c in cs) + "\n",
                            "half_to_float, silu, rmsnorm, softmax, rope and matvec")
    for k, c in enumerate(cs):
        if k >= len(lines) or not lines[k].strip():
            raise Fail(f"The test program printed nothing for {c.what}.", "a line of numbers", None)
        try:
            got = [float(v) for v in lines[k].split()]
        except ValueError:
            raise Fail(f"The test program's answer for {c.what} is not a list of numbers.", None, lines[k][:300]) from None
        problem = c.check(got)
        if problem:
            raise Fail(f"{c.what} is wrong: {problem}.", None, kit.clip(lines[k], 600))
