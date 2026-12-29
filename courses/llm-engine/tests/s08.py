"""Stage 8: attention for one position over the key-value cache, with grouped key-value heads.

The decision is how the cache stores its numbers. Two costs pull against each other: the bytes that a position keeps
busy, and how far the attention output moves away from the exact one."""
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
    cache_format(ctx)


# ------------------------------------------------------------------ the decision: how the cache stores its numbers

LAYERS, WINDOW, MEMORY = 28, 4096, 512 << 20  # the lesson's numbers: 512 MB for 4,096 positions of 28 layers
BYTES_LIMIT = MEMORY // WINDOW // LAYERS      # 4,681 bytes for each position of one layer
ERROR_LIMIT = 1.5                             # percent: half of what stage 9 leaves over
HEADS, KV_HEADS, HEAD_DIM = 16, 8, 128
SHORT, LONG = 80, 1200                        # positions in the cache
# How far the one large number of each key is from zero, where the others have size 1. Measured on Qwen3-0.6B with 145
# tokens: in the first layer, one block of 32 in ten holds a number at least 144 times the size of the other 31 (their
# root mean square), and it stands at the same places in every position. With 8 bits and one scale for such a block,
# the hidden state after layer 1 was 6 to 26 percent away from the exact one; stage 9 allows 6.
BIG = 100.0
# A query that points at one position gets its values back. Values of size 1 with an error of 1.5 percent need
# log2(1 / 0.015) = 6.06 bits each, however they are stored; the keys are counted as free.
BYTES_FLOOR = math.ceil(KV_HEADS * HEAD_DIM * math.log2(100 / ERROR_LIMIT) / 8)

CACHE_BODY = r"""
#include <cmath>
#include <cstdlib>
#include <new>
// Every byte that new hands out and delete has not taken back yet.
static long long g_held = 0;
void* operator new(std::size_t n) {
    char* p = (char*)std::malloc(n + 16);
    if (!p) throw std::bad_alloc();
    std::memcpy(p, &n, sizeof n);
    g_held += (long long)n;
    return p + 16;
}
void operator delete(void* p) noexcept {
    if (!p) return;
    std::size_t n;
    std::memcpy(&n, (char*)p - 16, sizeof n);
    g_held -= (long long)n;
    std::free((char*)p - 16);
}
void* operator new[](std::size_t n) { return operator new(n); }
void operator delete[](void* p) noexcept { operator delete(p); }
void operator delete(void* p, std::size_t) noexcept { operator delete(p); }
void operator delete[](void* p, std::size_t) noexcept { operator delete(p); }

struct Rng {  // xorshift64*, and pairs of normal numbers by Box and Muller: the same on every machine
    std::uint64_t s;
    double uniform() {
        s ^= s >> 12; s ^= s << 25; s ^= s >> 27;
        return (double)((s * 2685821657736338717ull) >> 11) / 9007199254740992.0;
    }
    float normal() {
        double u = 1.0 - uniform(), v = uniform();
        return (float)(std::sqrt(-2.0 * std::log(u)) * std::cos(6.283185307179586 * v));
    }
};

// For each line `seed positions heads kv_heads head_dim big queries`: fills a cache and prints the bytes it holds, its
// size(), and the error of the attention output as the size of the difference over the size of the exact output.
int main() {
    std::uint64_t seed; int T, H, KV, hd, queries; double big;
    while (std::cin >> seed >> T >> H >> KV >> hd >> big >> queries) {
        Rng r{seed};
        const std::size_t row = (std::size_t)KV * hd;
        std::vector<float> k(row * T), v(row * T), offset(row, 0.0f), q((std::size_t)H * hd), o(q.size());
        for (int g = 0; g < KV; ++g)  // one number of each key head is large, at the same place in every position
            offset[(std::size_t)g * hd + (int)(r.uniform() * hd)] = (float)(r.uniform() < 0.5 ? -big : big);
        for (int t = 0; t < T; ++t)
            for (std::size_t j = 0; j < row; ++j) {
                k[row * t + j] = r.normal() + offset[j];
                v[row * t + j] = r.normal();
            }
        const long long before = g_held;
        llm::KvCache cache(KV, hd, T);
        for (int t = 0; t < T; ++t) cache.append(&k[row * t], &v[row * t]);
        const long long held = g_held - before;
        double wrong = 0, size = 0;
        for (int n = 0; n < queries; ++n) {
            for (int h = 0; h < H; ++h) {  // each query head looks for four of the stored keys, mixed with noise
                float* qh = &q[(std::size_t)h * hd];
                const std::size_t g = (std::size_t)(h / (H / KV)) * hd;
                for (int d = 0; d < hd; ++d) qh[d] = 0.5f * r.normal();
                for (int a = 0; a < 4; ++a) {
                    const std::size_t t = (std::size_t)(r.uniform() * T);
                    for (int d = 0; d < hd; ++d) qh[d] += 0.8f * (k[row * t + g + d] - offset[g + d]);
                }
            }
            for (auto& x : o) x = 12345.0f;
            llm::attention(o.data(), q.data(), cache, T, H, KV, hd);
            std::vector<double> s(T), want(hd);
            for (int h = 0; h < H; ++h) {
                const std::size_t g = (std::size_t)(h / (H / KV)) * hd;
                double top = -1e300, sum = 0;
                for (int t = 0; t < T; ++t) {
                    double dot = 0;
                    for (int d = 0; d < hd; ++d) dot += (double)q[(std::size_t)h * hd + d] * k[row * t + g + d];
                    s[t] = dot / std::sqrt((double)hd);
                    top = std::max(top, s[t]);
                }
                for (double& x : s) sum += x = std::exp(x - top);
                std::fill(want.begin(), want.end(), 0.0);
                for (int t = 0; t < T; ++t)
                    for (int d = 0; d < hd; ++d) want[d] += s[t] / sum * v[row * t + g + d];
                for (int d = 0; d < hd; ++d) {
                    const double e = o[(std::size_t)h * hd + d] - want[d];
                    wrong += e * e;
                    size += want[d] * want[d];
                }
            }
        }
        std::printf("%lld %d %.9g\n", held, cache.size(), std::sqrt(wrong / size));
        std::fflush(stdout);
    }
    return 0;
}
"""


def cache_format(ctx):
    loads = [("few", SHORT, 0.0, 16), ("many", LONG, 0.0, 16), ("large", LONG, BIG, 16)]
    text = "".join(f"{ctx.rng.randrange(1, 1 << 40)} {t} {HEADS} {KV_HEADS} {HEAD_DIM} {big} {queries}\n"
                   for _, t, big, queries in loads)
    lines = kit.run_harness(ctx, "#include <algorithm>\n" + CACHE_BODY, text,
                            "KvCache(n_kv_head, head_dim, positions), append, size and attention over a KvCache", name="cache")
    got = {}
    for (name, t, big, _), line in zip(loads, lines):
        held, size, error = line.split()
        if int(size) != t:
            raise Fail(f"After {t} calls of append on an empty KvCache, size() must be {t}.", str(t), size)
        if not float(error) < 1.0:  # also catches nan
            raise Fail(f"attention over a KvCache of {t} positions gave numbers that have nothing to do with the exact "
                       "ones. Does append keep every number of the row, and does attention read the row of the right "
                       "position and key-value head?", "a difference of a few percent at most",
                       f"{100 * float(error):.0f} percent")
        if int(held) / t < BYTES_FLOOR:
            raise Fail(f"A KvCache with {t} positions held only {held} bytes of memory from `new`. The test counts there, so "
                       "keep the numbers in a std::vector or in memory that you get with `new`.",
                       f"at least {BYTES_FLOOR} bytes for each position", f"{int(held) / t:.0f} bytes")
        got[name] = (int(held) / t, 100 * float(error))
    think = "How many bytes does one number take, and how much of the memory you asked for is not in use?"
    for name, t in (("few", SHORT), ("many", LONG)):
        ctx.measure(f"memory for one position ({t:,} stored)", round(got[name][0]), "bytes", BYTES_FLOOR, BYTES_LIMIT,
                    think=think)
    ctx.measure("error of the attention output, ordinary keys", got["many"][1], "percent", None, ERROR_LIMIT,
                think="How far apart are two neighbouring values that your format can store?")
    ctx.measure("error of the attention output, one large number in each key", got["large"][1], "percent", None,
                ERROR_LIMIT, think="Which numbers share something with the large one, and what does that do to them?")
