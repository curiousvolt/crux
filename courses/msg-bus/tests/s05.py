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
#include "MPMCQueue.h"

// The yardstick: rigtorp::MPMCQueue (github.com/rigtorp/MPMCQueue), a widely used bounded lock-free
// queue for many producers and many consumers. Used here with many producers and one consumer.
struct Theirs {
    rigtorp::MPMCQueue<std::uint64_t> q{1024};
    bool try_push(std::uint64_t v) { return q.try_push(v); }
    std::optional<std::uint64_t> try_pop() { std::uint64_t v; if (!q.try_pop(v)) return std::nullopt; return v; }
};

// `producers` threads push (id << 56 | seq); the calling thread pops and checks each producer's order.
// Returns items per second.
template <class Q>
static double many_producers(Q& q, int producers, std::uint64_t per, const std::string& what, bool slow_consumer = false, bool pin = false) {
    std::atomic<int> gate{0};
    std::vector<std::thread> threads;
    for (int p = 0; p < producers; ++p)
        threads.emplace_back([&, p] {
            if (pin) h::pin_to(p + 1);
            h::start_gate(gate, producers + 1);
            for (std::uint64_t i = 0; i < per; ++i) {
                std::uint64_t v = ((std::uint64_t)p << 56) | i;
                while (!q.try_push(v)) {
                }
            }
        });
    if (pin) h::pin_to(0);
    h::start_gate(gate, producers + 1);
    auto t0 = std::chrono::steady_clock::now();  // the test's own clock
    std::vector<std::uint64_t> next(producers, 0);
    const std::uint64_t total = per * producers;
    for (std::uint64_t got = 0; got < total;) {
        auto v = q.try_pop();
        if (!v) continue;
        std::uint64_t p = *v >> 56, seq = *v & ((std::uint64_t(1) << 56) - 1);
        if (p >= (std::uint64_t)producers || seq != next[p])
            h::fail(what + ": item number " + h::S(got + 1) + " taken out; every producer's items must come out in that producer's order, none lost, none repeated",
                    p < (std::uint64_t)producers ? "producer " + h::S(p) + ", item " + h::S(next[p]) : "an item made by one of the " + h::S(producers) + " producers",
                    "producer " + h::S(p) + ", item " + h::S(seq));
        ++next[p];
        ++got;
        if (slow_consumer && (got & 255) == 0) {
            auto until = std::chrono::steady_clock::now() + std::chrono::microseconds(3);
            while (std::chrono::steady_clock::now() < until) {
            }
        }
    }
    auto t1 = std::chrono::steady_clock::now();
    for (auto& t : threads) t.join();
    auto extra = q.try_pop();
    h::expect(!extra.has_value(), what + ": try_pop() after all " + h::S(total) + " items were taken out", "empty (no value)", h::S(extra));
    return (double)total / std::chrono::duration<double>(t1 - t0).count();
}

static void body(std::uint64_t seed) {
    using namespace bus;
    std::mt19937_64 rng(seed);

    h::begin("layout: each position counter and each cell has a 64-byte cache line of its own", 10);
    h::expect(alignof(MpscQueue<std::uint64_t, 1024>) >= 64, "alignof(bus::MpscQueue<std::uint64_t, 1024>) (the position counters are aligned to 64 bytes)", ">= 64", h::S(alignof(MpscQueue<std::uint64_t, 1024>)));
    h::end_check();

    h::begin("single thread: MpscQueue<int, 8> capacity, FIFO order and a random mix of try_push and try_pop");
    {
        h::expect_eq("MpscQueue<int, 8>::capacity()", 8, (int)MpscQueue<int, 8>::capacity());
        MpscQueue<int, 8> q;
        h::expect_eq("try_pop() on a new MpscQueue<int, 8>", false, q.try_pop().has_value());
        int pushed = 0;
        while (q.try_push(pushed) && pushed < 100) ++pushed;
        h::expect(pushed >= 7 && pushed <= 8, "number of try_push calls that said true before the first false, on an empty MpscQueue<int, 8>", "8 (the queue holds N items)", h::S(pushed));
        for (int i = 0; i < pushed; ++i) h::expect_eq("try_pop() number " + h::S(i + 1) + " (FIFO order)", i, q.try_pop().value_or(-1));
        h::expect_eq("try_pop() after everything was taken out", false, q.try_pop().has_value());
        MpscQueue<int, 4> r;
        std::deque<int> model;
        int next = 0;
        for (int i = 0; i < 20000; ++i) {
            if (rng() % 2) {
                bool ok = r.try_push(next);
                if (model.size() + 1 < 4) h::expect(ok, "operation " + h::S(i) + ": try_push(" + h::S(next) + ") on a MpscQueue<int, 4> with " + h::S(model.size()) + " items inside", "true", "false");
                if (model.size() >= 4) h::expect(!ok, "operation " + h::S(i) + ": try_push(" + h::S(next) + ") on a full MpscQueue<int, 4>", "false", "true");
                if (ok) model.push_back(next);
                ++next;
            } else {
                auto v = r.try_pop();
                if (model.empty()) h::expect(!v.has_value(), "operation " + h::S(i) + ": try_pop() on an empty MpscQueue<int, 4>", "empty (no value)", h::S(v));
                else {
                    h::expect(v.has_value(), "operation " + h::S(i) + ": try_pop() with " + h::S(model.size()) + " items inside", h::S(model.front()), "empty (no value)");
                    h::expect_eq("operation " + h::S(i) + ": try_pop() on a MpscQueue<int, 4>", model.front(), *v);
                    model.pop_front();
                }
            }
        }
    }

    h::begin("4 producer threads and 1 consumer: 1.5 million items each through MpscQueue<std::uint64_t, 1024>", 20);
    { auto q = std::make_unique<MpscQueue<std::uint64_t, 1024>>(); many_producers(*q, 4, 1500000, "4 producers, MpscQueue<std::uint64_t, 1024>"); }
    h::begin("3 producer threads and 1 consumer on a tiny MpscQueue<std::uint64_t, 8>: 400 000 items each", 20);
    { auto q = std::make_unique<MpscQueue<std::uint64_t, 8>>(); many_producers(*q, 3, 400000, "3 producers, MpscQueue<std::uint64_t, 8>"); }
    h::begin("4 producer threads and a slow consumer on MpscQueue<std::uint64_t, 64> (the queue is often full): 200 000 items each", 20);
    { auto q = std::make_unique<MpscQueue<std::uint64_t, 64>>(); many_producers(*q, 4, 200000, "4 producers and a slow consumer, MpscQueue<std::uint64_t, 64>", true); }
    h::begin("2 producer threads, MpscQueue<std::uint64_t, 2>: 300 000 items each", 20);
    { auto q = std::make_unique<MpscQueue<std::uint64_t, 2>>(); many_producers(*q, 2, 300000, "2 producers, MpscQueue<std::uint64_t, 2>"); }

    h::begin("speed: your MpscQueue<std::uint64_t, 1024> against rigtorp::MPMCQueue<std::uint64_t>(1024), 4 producers and 1 consumer, 5 paired runs", 60);
    {
        // Same method as stage 3: each thread on its own core, the yardstick and yours measured one
        // right after the other (who goes first alternates), the median of the 5 ratios judged.
        { Theirs w; many_producers(w, 4, 200000, "rigtorp::MPMCQueue (warm-up)", false, true); }
        std::vector<double> ratio, ours, theirs;
        for (int run = 0; run < 5; ++run) {
            double t, y;
            auto measure_theirs = [&] { auto q = std::make_unique<Theirs>(); t = many_producers(*q, 4, 500000, "rigtorp::MPMCQueue", false, true); };
            auto measure_yours = [&] { auto q = std::make_unique<MpscQueue<std::uint64_t, 1024>>(); y = many_producers(*q, 4, 500000, "your MpscQueue", false, true); };
            if (run % 2 == 0) { measure_theirs(); measure_yours(); } else { measure_yours(); measure_theirs(); }
            ours.push_back(y); theirs.push_back(t); ratio.push_back(y / t);
        }
        std::sort(ratio.begin(), ratio.end()); std::sort(ours.begin(), ours.end()); std::sort(theirs.begin(), theirs.end());
        double r = ratio[2];
        char buf[400];
        std::snprintf(buf, sizeof buf, "your MpscQueue: %.1f million items per second; rigtorp::MPMCQueue on the same cores: %.1f million. Paired ratio (yours / rigtorp's): %.2f", ours[2] / 1e6, theirs[2] / 1e6, r);
        h::info(buf);
        if (r < 0.5) {
            char ac[160];
            std::snprintf(ac, sizeof ac, "%.2f times rigtorp's (%.1f against %.1f million per second)", r, ours[2] / 1e6, theirs[2] / 1e6);
            h::fail("items per second with 4 producer threads and one consumer, each on its own core, compared with rigtorp::MPMCQueue measured next to it (median of 5 pairs)", "at least 0.5 times rigtorp's", ac);
        }
    }
    h::end_check();
}
"""


def run(ctx):
    kit.check_no_mutex(ctx, "MpscQueue")
    mpmc = kit.vendor("MPMCQueue.h")
    kit.run_harness(ctx, BODY, "the MpscQueue test program", "bus::MpscQueue<std::uint64_t, N> with several threads",
                    timeout=100, extra_includes=[mpmc.parent])
