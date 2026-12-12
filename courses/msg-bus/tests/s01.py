"""Stage 1: ring. A bounded FIFO, one thread only."""
import importlib.util
import sys
from pathlib import Path


def _load_kit():
    name = "msgbus_kit"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parent / "kit.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


kit = _load_kit()

BODY = r"""
static std::atomic<long long> g_allocs{0};
void* operator new(std::size_t n) { g_allocs++; void* p = std::malloc(n ? n : 1); if (!p) throw std::bad_alloc(); return p; }
void operator delete(void* p) noexcept { std::free(p); }
void operator delete(void* p, std::size_t) noexcept { std::free(p); }

static_assert(bus::Ring<int, 16>::capacity() == 16, "capacity() must be a constexpr static function returning N");

struct P3 {
    int a; double b; char c[5];
    bool operator==(const P3& o) const { return a == o.a && b == o.b && std::memcmp(c, o.c, 5) == 0; }
};
inline std::ostream& operator<<(std::ostream& o, const P3& p) { return o << "{" << p.a << "," << p.b << "}"; }

template <std::size_t N>
static void model_check(std::mt19937_64& rng, int ops, int push_percent) {
    bus::Ring<int, N> r;
    std::deque<int> model;
    int next = 1;
    std::string log;
    for (int i = 0; i < ops; ++i) {
        bool do_push = (int)(rng() % 100) < push_percent;
        std::string where = "operation " + h::S(i) + " of a random mix of try_push and try_pop on Ring<int, " + h::S(N) + ">";
        if (do_push) {
            bool expect_ok = model.size() < N;
            bool got = r.try_push(next);
            h::expect_eq(where + ": try_push(" + h::S(next) + ") with " + h::S(model.size()) + " items inside", expect_ok, got);
            if (got) { model.push_back(next); }
            ++next;
        } else {
            auto got = r.try_pop();
            if (model.empty()) {
                h::expect(!got.has_value(), where + ": try_pop() on an empty ring", "empty (no value)", h::S(got));
            } else {
                h::expect(got.has_value(), where + ": try_pop() with " + h::S(model.size()) + " items inside", h::S(model.front()), "empty (no value)");
                h::expect_eq(where + ": try_pop()", model.front(), *got);
                model.pop_front();
            }
        }
        h::expect_eq(where + ": size()", model.size(), r.size());
    }
}

static void body(std::uint64_t seed) {
    using namespace bus;
    std::mt19937_64 rng(seed);

    h::begin("a new Ring<int, 8>: capacity(), size() and try_pop() on a ring with nothing in it");
    {
        Ring<int, 8> r;
        h::expect_eq("Ring<int, 8>::capacity()", 8, (int)Ring<int, 8>::capacity());
        h::expect_eq("r.size() on a new Ring<int, 8>", 0, (int)r.size());
        auto v = r.try_pop();
        h::expect(!v.has_value(), "r.try_pop() on a new, empty Ring<int, 8>", "empty (no value)", h::S(v));
    }

    h::begin("Ring<int, 8>: filling it with 8 items, then pushing a 9th");
    {
        Ring<int, 8> r;
        for (int i = 0; i < 8; ++i) {
            h::expect_eq("Ring<int, 8>: try_push(" + h::S(i * 10) + ") as item number " + h::S(i + 1) + " into an empty ring (it holds exactly 8)", true, r.try_push(i * 10));
            h::expect_eq("r.size() after " + h::S(i + 1) + " pushes", i + 1, (int)r.size());
        }
        h::expect_eq("Ring<int, 8>: try_push(99) when 8 items are inside (the ring is full)", false, r.try_push(99));
        h::expect_eq("Ring<int, 8>: try_push(99) a second time when full", false, r.try_push(99));
        h::expect_eq("r.size() of a full Ring<int, 8>", 8, (int)r.size());
        for (int i = 0; i < 8; ++i) {
            auto v = r.try_pop();
            h::expect(v.has_value(), "r.try_pop() number " + h::S(i + 1) + " on a full Ring<int, 8>", h::S(i * 10), "empty (no value)");
            h::expect_eq("r.try_pop() number " + h::S(i + 1) + " (items come out in the order they went in, and a failed push must not overwrite anything)", i * 10, *v);
        }
        auto v = r.try_pop();
        h::expect(!v.has_value(), "r.try_pop() after all 8 items were taken out", "empty (no value)", h::S(v));
        h::expect_eq("r.size() after emptying the ring", 0, (int)r.size());
    }

    h::begin("Ring<int, 2>, the smallest ring: it must hold exactly 2 items");
    {
        Ring<int, 2> r;
        h::expect_eq("Ring<int, 2>: first try_push(5)", true, r.try_push(5));
        h::expect_eq("Ring<int, 2>: second try_push(6)", true, r.try_push(6));
        h::expect_eq("Ring<int, 2>: third try_push(7) when 2 items are inside", false, r.try_push(7));
        h::expect_eq("Ring<int, 2>: try_pop()", 5, r.try_pop().value_or(-1));
        h::expect_eq("Ring<int, 2>: try_push(8) after one item was taken out", true, r.try_push(8));
        h::expect_eq("Ring<int, 2>: try_pop()", 6, r.try_pop().value_or(-1));
        h::expect_eq("Ring<int, 2>: try_pop()", 8, r.try_pop().value_or(-1));
        h::expect_eq("Ring<int, 2>: try_pop() when empty gives no value", false, r.try_pop().has_value());
    }

    h::begin("wrapping: Ring<int, 4> goes round its slots many times (push 3, pop 3, over and over)");
    {
        Ring<int, 4> r;
        int next = 0, expect_next = 0;
        for (int round = 0; round < 2000; ++round) {
            int batch = 1 + (int)(rng() % 4);
            for (int i = 0; i < batch; ++i) {
                h::expect_eq("round " + h::S(round) + ": try_push(" + h::S(next) + ") into a Ring<int, 4> that has " + h::S(r.size()) + " items", true, r.try_push(next));
                ++next;
            }
            for (int i = 0; i < batch; ++i) {
                auto v = r.try_pop();
                h::expect(v.has_value(), "round " + h::S(round) + ": try_pop() while " + h::S(batch - i) + " items should be inside", h::S(expect_next), "empty (no value)");
                h::expect_eq("round " + h::S(round) + ": try_pop()", expect_next, *v);
                ++expect_next;
            }
            h::expect_eq("round " + h::S(round) + ": r.size() when everything was taken out", 0, (int)r.size());
        }
    }

    h::begin("random pushes and pops on Ring<int, 4>, 8 and 64 compared with a std::deque");
    model_check<4>(rng, 30000, 50);
    model_check<8>(rng, 30000, 60);
    model_check<64>(rng, 30000, 45);
    model_check<64>(rng, 30000, 80);

    h::begin("a struct as the item type, and a large Ring<std::uint64_t, 1 << 20> filled to the last slot");
    {
        Ring<P3, 4> r;
        P3 a{1, 2.5, {'a', 'b', 'c', 'd', 'e'}};
        P3 b{-7, -0.125, {'x', 'y', 'z', 'w', 'v'}};
        r.try_push(a);
        r.try_push(b);
        auto x = r.try_pop();
        h::expect(x.has_value(), "Ring<P3, 4>: try_pop() after two pushes of a struct", h::S(a), "empty (no value)");
        h::expect_eq("Ring<P3, 4>: first struct popped (a struct with an int, a double and 5 chars)", a, *x);
        auto y = r.try_pop();
        h::expect(y.has_value(), "Ring<P3, 4>: second try_pop()", h::S(b), "empty (no value)");
        h::expect_eq("Ring<P3, 4>: second struct popped", b, *y);

        constexpr std::size_t BIG = std::size_t(1) << 20;
        auto big = std::make_unique<Ring<std::uint64_t, BIG>>();
        for (std::size_t i = 0; i < BIG; ++i)
            if (!big->try_push(i * 3 + 1)) h::fail("Ring<std::uint64_t, 1048576>: try_push number " + h::S(i + 1) + " into an empty ring", "true", "false (ring reported full too early)");
        h::expect_eq("Ring<std::uint64_t, 1048576>: try_push when all 1048576 slots are used", false, big->try_push(1));
        h::expect_eq("big ring size()", BIG, big->size());
        for (std::size_t i = 0; i < BIG; ++i) {
            auto v = big->try_pop();
            if (!v || *v != i * 3 + 1) h::fail("Ring<std::uint64_t, 1048576>: try_pop number " + h::S(i + 1), h::S(i * 3 + 1), h::S(v));
        }
        h::expect_eq("big ring: try_pop() when empty", false, big->try_pop().has_value());
    }

    h::begin("no memory is allocated by try_push, try_pop or size once the ring exists");
    {
        Ring<int, 8> r;
        long long before = g_allocs.load();
        for (int i = 0; i < 100000; ++i) {
            r.try_push(i);
            r.try_push(i + 1);
            (void)r.size();
            (void)r.try_pop();
            (void)r.try_pop();
        }
        long long after = g_allocs.load();
        h::expect_eq("number of calls to operator new during 100000 rounds of try_push, try_pop and size (the ring must not allocate after it is built)", 0LL, after - before);
    }
    h::end_check();
}
"""

NEGATIVE = """#include "bus.hpp"
int main() {
    (void)sizeof(bus::Ring<int, 6>);
    (void)sizeof(bus::Ring<int, 1>);
    (void)sizeof(bus::Ring<int, 0>);
    (void)sizeof(bus::Ring<int, 2097152>);
    return 0;
}
"""


def run(ctx):
    kit.run_harness(ctx, BODY, "the Ring test program", "bus::Ring<int, 8>, Ring<int, 2>, Ring<std::uint64_t, 1 << 20>", timeout=40)
    kit.check_compile_fails(
        ctx, NEGATIVE, [3, 4, 5, 6],
        "A program that makes a Ring<int, 6>, Ring<int, 1>, Ring<int, 0> and Ring<int, 2097152> must not compile "
        "(N must be a power of two from 2 to 2^20; use static_assert).")
