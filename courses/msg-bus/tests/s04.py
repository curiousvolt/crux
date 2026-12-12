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
// Reference: sorted copy of what was recorded.
struct Ref {
    std::vector<std::uint64_t> v;
    void add(std::uint64_t x) { v.push_back(x); }
    void sort() { std::sort(v.begin(), v.end()); }
    // The values a correct percentile(p) may return (before the 1 percent allowance). Dyadic p is exact: one answer.
    std::vector<std::uint64_t> expect(double p, bool strict) const {
        std::size_t n = v.size();
        double x = p * (double)n / 100.0;
        std::vector<std::size_t> ranks;
        double nearest = std::round(x);
        if (!strict && std::fabs(x - nearest) < 1e-9) { ranks.push_back((std::size_t)nearest); ranks.push_back((std::size_t)nearest + 1); }
        else ranks.push_back((std::size_t)std::ceil(x));
        std::vector<std::uint64_t> out;
        for (std::size_t r : ranks) {
            if (r < 1) r = 1;
            if (r > n) r = n;
            out.push_back(v[r - 1]);
        }
        return out;
    }
};

static std::string sample(const Ref& r) {
    std::string s = "[";
    for (std::size_t i = 0; i < r.v.size() && i < 12; ++i) s += (i ? ", " : "") + h::S(r.v[i]);
    if (r.v.size() > 12) s += ", ... (" + h::S(r.v.size()) + " values)";
    return s + "] (sorted)";
}

static bool near_enough(std::uint64_t got, std::uint64_t want, bool exact) {
    if (exact) return got == want;
    double d = got > want ? (double)(got - want) : (double)(want - got);
    return d <= 0.01 * (double)want;
}

static void check_pct(const std::string& what, const bus::Histogram& hist, const Ref& ref, double p, bool strict, bool all_small) {
    std::uint64_t got = hist.percentile(p);
    auto want = ref.expect(p, strict);
    for (auto w : want)
        if (near_enough(got, w, all_small && w <= 1000000)) return;
    std::string ex = h::S(want[0]);
    if (want.size() > 1) ex += " (or " + h::S(want[1]) + ")";
    ex += all_small ? " exactly" : ", give or take 1 percent";
    h::fail(what + ": percentile(" + h::S(p) + ") after recording " + sample(ref) + " (the smallest recorded value v such that at least " + h::S(p) + " percent of the values are <= v)", ex, h::S(got));
}

static void check_basics(const std::string& what, const bus::Histogram& hist, const Ref& ref, bool all_small) {
    h::expect_eq(what + ": count() after recording " + sample(ref), (std::uint64_t)ref.v.size(), hist.count());
    if (!near_enough(hist.min(), ref.v.front(), all_small && ref.v.front() <= 1000000))
        h::fail(what + ": min() after recording " + sample(ref), h::S(ref.v.front()), h::S(hist.min()));
    if (!near_enough(hist.max(), ref.v.back(), all_small && ref.v.back() <= 1000000))
        h::fail(what + ": max() after recording " + sample(ref), h::S(ref.v.back()), h::S(hist.max()));
}

static const double kStrictP[] = {0, 12.5, 25, 37.5, 50, 62.5, 75, 87.5, 100};
static const double kOtherP[] = {1, 5, 10, 33.3, 51, 66.6, 90, 95, 99, 99.9, 99.99};

static void body(std::uint64_t seed) {
    using namespace bus;
    std::mt19937_64 rng(seed);

    h::begin("an empty Histogram: count(), min(), max() and percentile() are all 0");
    {
        Histogram hist;
        h::expect_eq("count() of an empty Histogram", (std::uint64_t)0, hist.count());
        h::expect_eq("min() of an empty Histogram", (std::uint64_t)0, hist.min());
        h::expect_eq("max() of an empty Histogram", (std::uint64_t)0, hist.max());
        for (double p : {0.0, 50.0, 99.0, 100.0})
            h::expect_eq("percentile(" + h::S(p) + ") of an empty Histogram", (std::uint64_t)0, hist.percentile(p));
    }

    h::begin("one value: record(42), then every percentile is 42");
    {
        Histogram hist;
        hist.record(42);
        h::expect_eq("count() after record(42)", (std::uint64_t)1, hist.count());
        h::expect_eq("min() after record(42)", (std::uint64_t)42, hist.min());
        h::expect_eq("max() after record(42)", (std::uint64_t)42, hist.max());
        for (double p : {0.0, 1.0, 50.0, 99.9, 100.0})
            h::expect_eq("percentile(" + h::S(p) + ") after record(42)", (std::uint64_t)42, hist.percentile(p));
    }

    h::begin("the numbers 1 to 10 recorded in a mixed order: percentile(50) is 5 and percentile(51) is 6");
    {
        Histogram hist;
        for (int x : {7, 3, 10, 1, 5, 9, 2, 8, 4, 6}) hist.record(x);
        h::expect_eq("percentile(0) after recording 1..10 (the minimum)", (std::uint64_t)1, hist.percentile(0));
        h::expect_eq("percentile(10) after recording 1..10", (std::uint64_t)1, hist.percentile(10));
        h::expect_eq("percentile(10.5) after recording 1..10 (at least 10.5 percent needs 2 values)", (std::uint64_t)2, hist.percentile(10.5));
        h::expect_eq("percentile(50) after recording 1..10 (exactly 50 percent are <= 5)", (std::uint64_t)5, hist.percentile(50));
        h::expect_eq("percentile(51) after recording 1..10 (5 values are only 50 percent)", (std::uint64_t)6, hist.percentile(51));
        h::expect_eq("percentile(90) after recording 1..10", (std::uint64_t)9, hist.percentile(90));
        h::expect_eq("percentile(99) after recording 1..10", (std::uint64_t)10, hist.percentile(99));
        h::expect_eq("percentile(100) after recording 1..10 (the maximum)", (std::uint64_t)10, hist.percentile(100));
    }

    h::begin("random small sets, values up to 1 000 000: every percentile must be exact", 20);
    for (int round = 0; round < 60; ++round) {
        std::size_t n = 1 + rng() % (round < 30 ? 40 : 3000);
        std::uint64_t top = round % 3 == 0 ? 20 : (round % 3 == 1 ? 1000 : 1000000);
        Histogram hist;
        Ref ref;
        for (std::size_t i = 0; i < n; ++i) {
            std::uint64_t x = rng() % (top + 1);
            if (round % 7 == 0 && i == 0) x = 1000000;
            hist.record(x);
            ref.add(x);
        }
        ref.sort();
        std::string what = "Histogram, set " + h::S(round + 1);
        check_basics(what, hist, ref, true);
        for (double p : kStrictP) check_pct(what, hist, ref, p, true, true);
        for (double p : kOtherP) check_pct(what, hist, ref, p, false, true);
        for (int k = 0; k < 6; ++k) check_pct(what, hist, ref, (double)(rng() % 100000) / 1000.0, false, true);
        // percentiles never go down as p goes up
        std::uint64_t last = 0;
        for (double p = 0; p <= 100; p += 2.5) {
            std::uint64_t v = hist.percentile(p);
            h::expect(v >= last, what + ": percentile(" + h::S(p) + ") must not be smaller than the percentile before it", ">= " + h::S(last), h::S(v));
            last = v;
        }
    }

    h::begin("large values from 1 000 001 up to 2^40: every answer within 1 percent", 20);
    for (int round = 0; round < 40; ++round) {
        std::size_t n = 1 + rng() % (round < 20 ? 30 : 2000);
        Histogram hist;
        Ref ref;
        for (std::size_t i = 0; i < n; ++i) {
            int bits = 1 + (int)(rng() % 40);
            std::uint64_t x = (rng() >> (64 - bits)) + (round % 4 == 0 ? 1000001 : 0);
            if (round % 5 == 0 && i % 3 == 0) x = rng() % 1000001;  // a mix of small and large
            if (x > (std::uint64_t(1) << 40)) x = std::uint64_t(1) << 40;
            hist.record(x);
            ref.add(x);
        }
        ref.sort();
        std::string what = "Histogram, large set " + h::S(round + 1);
        check_basics(what, hist, ref, false);
        for (double p : kStrictP) check_pct(what, hist, ref, p, true, false);
        for (double p : kOtherP) check_pct(what, hist, ref, p, false, false);
    }
    {
        Histogram hist;
        hist.record(std::uint64_t(1) << 40);
        hist.record(1000000);
        hist.record(1000001);
        h::expect_eq("percentile(0) after record(2^40), record(1000000), record(1000001): the value 1000000 itself must be exact", (std::uint64_t)1000000, hist.percentile(0));
        Ref ref; ref.add(1000000); ref.add(1000001); ref.add(std::uint64_t(1) << 40); ref.sort();
        check_pct("Histogram with 2^40", hist, ref, 66.0, false, false);
        check_pct("Histogram with 2^40", hist, ref, 100.0, true, false);
    }

    h::begin("a Histogram does not keep every value: 40 million record() calls must not grow memory", 20);
    {
        Histogram hist;
        std::uint64_t x = 88172645463325252ull ^ seed;
        auto next = [&]() { x ^= x << 13; x ^= x >> 7; x ^= x << 17; return x; };
        for (int i = 0; i < 1000; ++i) hist.record(next() % 5000);
        std::size_t base = h::peak_working_set();
        const std::uint64_t total = 40000000;
        for (std::uint64_t i = 0; i < total; ++i) {
            std::uint64_t r = next();
            hist.record((r % 3 == 0) ? (r >> 8) % 1000000 : (r >> 24) & ((std::uint64_t(1) << 40) - 1));
            if ((i & 0xFFFFF) == 0xFFFFF) {
                std::size_t grew = h::peak_working_set() - base;
                if (grew > (std::size_t)64 << 20)
                    h::fail("Histogram memory after " + h::S(i + 1) + " calls to record() with many different values (memory must stay the same however many values are recorded)", "less than 64 MB of growth", h::S(grew >> 20) + " MB of growth and still rising");
            }
        }
        std::size_t grew = h::peak_working_set() - base;
        h::expect(grew <= ((std::size_t)64 << 20), "Histogram memory after 40 million calls to record()", "less than 64 MB of growth", h::S(grew >> 20) + " MB of growth");
        h::expect_eq("count() after 40 million record() calls", total + 1000, hist.count());
        std::uint64_t p50 = hist.percentile(50), p99 = hist.percentile(99);
        h::expect(p50 <= p99 && p99 <= hist.max() && hist.min() <= p50, "percentile(50), percentile(99), max() and min() after 40 million values must be in order", "min <= p50 <= p99 <= max", h::S(hist.min()) + ", " + h::S(p50) + ", " + h::S(p99) + ", " + h::S(hist.max()));
    }

    h::begin("now_ns(): nanoseconds that never go backwards", 10);
    {
        std::uint64_t last = bus::now_ns();
        for (int i = 0; i < 200000; ++i) {
            std::uint64_t t = bus::now_ns();
            h::expect(t >= last, "now_ns() called again and again must never go back", ">= " + h::S(last), h::S(t));
            last = t;
        }
        std::uint64_t a = bus::now_ns();
        std::this_thread::sleep_for(std::chrono::milliseconds(60));
        std::uint64_t b = bus::now_ns();
        h::expect(b - a >= 50000000ull && b - a <= 1500000000ull, "now_ns() before and after a sleep of 60 milliseconds (60 000 000 ns)", "a difference of about 60 000 000", h::S(b - a));
    }
    h::end_check();
}
"""


def run(ctx):
    kit.run_harness(ctx, BODY, "the Histogram test program", "bus::Histogram and bus::now_ns()", timeout=50)
