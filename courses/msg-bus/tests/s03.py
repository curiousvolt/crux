"""Stage 3: fast. Compared with rigtorp::SPSCQueue on the same machine."""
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
#include <x86intrin.h>
#include "SPSCQueue.h"

// The yardstick: rigtorp::SPSCQueue (github.com/rigtorp/SPSCQueue), a widely used lock-free
// single-producer single-consumer queue, compiled with the same flags in the same program.
struct Yours {
    bus::Ring<std::uint64_t, 1024> q;
    bool push(std::uint64_t v) { return q.try_push(v); }
    bool pop(std::uint64_t& v) { auto o = q.try_pop(); if (!o) return false; v = *o; return true; }
};
struct Theirs {
    rigtorp::SPSCQueue<std::uint64_t> q{1024};
    bool push(std::uint64_t v) { return q.try_push(v); }
    bool pop(std::uint64_t& v) { return q.try_pop(v); }
};

// The test's own clock: the CPU's time-stamp counter, converted to nanoseconds. steady_clock on
// Windows only ticks every 100 ns, too coarse for one round trip.
static double g_ticks_per_ns = 1;
static void calibrate() {
    auto t0 = std::chrono::steady_clock::now();
    std::uint64_t c0 = __rdtsc();
    while (std::chrono::steady_clock::now() - t0 < std::chrono::milliseconds(100)) {
    }
    double ns = (double)std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now() - t0).count();
    g_ticks_per_ns = (double)(__rdtsc() - c0) / ns;
}

// Items per second, one producer thread and one consumer thread, each pinned to its own core.
template <class Q>
static double rate(const std::string& who, std::uint64_t items) {
    auto q = std::make_unique<Q>();
    std::atomic<int> gate{0};
    std::thread producer([&] {
        h::pin_to(1);
        h::start_gate(gate, 2);
        for (std::uint64_t i = 0; i < items; ++i)
            while (!q->push(i)) {
            }
    });
    h::start_gate(gate, 2);
    auto t0 = std::chrono::steady_clock::now();
    std::uint64_t sum = 0, v;
    for (std::uint64_t got = 0; got < items;)
        if (q->pop(v)) { sum += v; ++got; }
    auto t1 = std::chrono::steady_clock::now();
    producer.join();
    h::expect_eq(who + ": the sum of all items taken out (nothing lost or repeated)", items * (items - 1) / 2, sum);
    return (double)items / std::chrono::duration<double>(t1 - t0).count();
}

// Median round trip in nanoseconds: one thread sends a number through queue A, the other sends it
// back through queue B. The first tenth of the trips is a warm-up and is not counted.
template <class Q>
static double round_trip_p50(const std::string& who, int trips) {
    auto a = std::make_unique<Q>(), b = std::make_unique<Q>();
    std::vector<std::uint64_t> d(trips);
    std::thread echo([&] {
        h::pin_to(1);
        std::uint64_t v;
        for (int i = 0; i < trips; ++i) {
            while (!a->pop(v)) {
            }
            while (!b->push(v)) {
            }
        }
    });
    for (int i = 0; i < trips; ++i) {
        std::uint64_t t = __rdtsc(), v;
        while (!a->push((std::uint64_t)i)) {
        }
        while (!b->pop(v)) {
        }
        if (v != (std::uint64_t)i) h::fail(who + ": round trip number " + h::S(i) + " came back with the wrong number", h::S(i), h::S(v));
        d[i] = __rdtsc() - t;
    }
    echo.join();
    std::sort(d.begin() + trips / 10, d.end());
    return (double)d[trips / 10 + (trips - trips / 10) / 2] / g_ticks_per_ns;
}

static double median(std::vector<double> v) {
    std::sort(v.begin(), v.end());
    return v[v.size() / 2];
}

static void body(std::uint64_t seed) {
    (void)seed;
    h::begin("layout: the two indices and each thread's private fields sit in their own 128-byte blocks, so the class must be aligned to 128 bytes", 10);
    h::expect(alignof(bus::Ring<std::uint64_t, 1024>) >= 128, "alignof(bus::Ring<std::uint64_t, 1024>) (the blocks are aligned to 128 bytes)", ">= 128", h::S(alignof(bus::Ring<std::uint64_t, 1024>)));
    h::end_check();
    h::begin("speed: your Ring<std::uint64_t, 1024> against rigtorp::SPSCQueue<std::uint64_t>(1024), items per second and median round trip, 5 paired runs", 90);
    h::pin_to(0);
    calibrate();
    // Each run measures the yardstick and then yours straight after, on the same two cores, and
    // keeps the ratio. The median of 5 ratios is what is judged: a slow moment of the machine
    // affects both halves of a pair, so it mostly cancels out.
    std::vector<double> rate_ratio, rt_ratio, ours_rate, theirs_rate, ours_rt, theirs_rt;
    rate<Theirs>("rigtorp::SPSCQueue", 2000000);  // warm-up, not counted: the first run on fresh cores is slower
    rate<Yours>("your Ring<std::uint64_t, 1024>", 2000000);
    for (int run = 0; run < 5; ++run) {
        // Who goes first alternates, so that going first or second favours nobody.
        double tr, yr, tt, yt;
        if (run % 2 == 0) {
            tr = rate<Theirs>("rigtorp::SPSCQueue", 10000000);
            yr = rate<Yours>("your Ring<std::uint64_t, 1024>", 10000000);
            tt = round_trip_p50<Theirs>("rigtorp::SPSCQueue", 100000);
            yt = round_trip_p50<Yours>("your Ring<std::uint64_t, 1024>", 100000);
        } else {
            yr = rate<Yours>("your Ring<std::uint64_t, 1024>", 10000000);
            tr = rate<Theirs>("rigtorp::SPSCQueue", 10000000);
            yt = round_trip_p50<Yours>("your Ring<std::uint64_t, 1024>", 100000);
            tt = round_trip_p50<Theirs>("rigtorp::SPSCQueue", 100000);
        }
        theirs_rate.push_back(tr); ours_rate.push_back(yr); theirs_rt.push_back(tt); ours_rt.push_back(yt);
        rate_ratio.push_back(yr / tr);
        rt_ratio.push_back(yt / tt);
    }
    double rr = median(rate_ratio), tr = median(rt_ratio);
    char buf[400];
    std::snprintf(buf, sizeof buf, "your Ring: %.0f million items per second, median round trip %.0f ns. rigtorp::SPSCQueue on the same two cores: %.0f million per second, %.0f ns. Paired ratios (yours / rigtorp's): speed %.2f, round trip %.2f",
                  median(ours_rate) / 1e6, median(ours_rt), median(theirs_rate) / 1e6, median(theirs_rt), rr, tr);
    h::info(buf);
    if (rr < 0.5) {
        char ac[120];
        std::snprintf(ac, sizeof ac, "%.2f times rigtorp's (%.0f against %.0f million per second)", rr, median(ours_rate) / 1e6, median(theirs_rate) / 1e6);
        h::fail("items per second with one producer and one consumer thread on two cores, compared with rigtorp::SPSCQueue measured next to it (median of 5 pairs)", "at least 0.5 times rigtorp's", ac);
    }
    if (tr > 1.5) {
        char ac[120];
        std::snprintf(ac, sizeof ac, "%.2f times rigtorp's (%.0f ns against %.0f ns)", tr, median(ours_rt), median(theirs_rt));
        h::fail("median round trip (one thread sends a number through one ring, the other sends it back through a second ring), compared with rigtorp::SPSCQueue measured next to it (median of 5 pairs)", "at most 1.5 times rigtorp's", ac);
    }
    h::end_check();
}
"""


def run(ctx):
    spsc = kit.vendor("SPSCQueue.h")
    kit.run_harness(ctx, BODY, "the speed test program", "bus::Ring<std::uint64_t, 1024> in a speed test",
                    timeout=90, extra_includes=[spsc.parent])
