"""Stage 4: latency. A histogram of times, and the clock."""
import importlib.util
import math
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

// Is this the right value, or at least one near it? How near is a cost, and is measured at the end. The values of
// these checks lie at least 2.5 times apart, so an answer for the wrong rank is always outside.
static bool right_rank(std::uint64_t got, std::uint64_t want) { return got >= want / 1.6 && got <= want * 1.6; }

static void check_pct(const std::string& what, const bus::Histogram& hist, const Ref& ref, double p, bool strict) {
    std::uint64_t got = hist.percentile(p);
    auto want = ref.expect(p, strict);
    for (auto w : want)
        if (right_rank(got, w)) return;
    std::string ex = h::S(want[0]);
    if (want.size() > 1) ex += " (or " + h::S(want[1]) + ")";
    h::fail(what + ": percentile(" + h::S(p) + ") after recording " + sample(ref) + " (the smallest recorded value v such that at least " + h::S(p) + " percent of the values are <= v)", ex + ", or a value near it", h::S(got));
}

static void check_basics(const std::string& what, const bus::Histogram& hist, const Ref& ref) {
    h::expect_eq(what + ": count() after recording " + sample(ref), (std::uint64_t)ref.v.size(), hist.count());
    h::expect_eq(what + ": min() after recording " + sample(ref), ref.v.front(), hist.min());
    h::expect_eq(what + ": max() after recording " + sample(ref), ref.v.back(), hist.max());
    std::uint64_t last = 0;
    for (double p = 0; p <= 100; p += 2.5) {
        std::uint64_t v = hist.percentile(p);
        h::expect(v >= last, what + ": percentile(" + h::S(p) + ") must not be smaller than the percentile before it", ">= " + h::S(last), h::S(v));
        h::expect(v >= ref.v.front() && v <= ref.v.back(), what + ": percentile(" + h::S(p) + ") after recording " + sample(ref) + " must lie between min() and max()", h::S(ref.v.front()) + " to " + h::S(ref.v.back()), h::S(v));
        last = v;
    }
}

static const double kStrictP[] = {0, 12.5, 25, 37.5, 50, 62.5, 75, 87.5, 100};
static const double kOtherP[] = {1, 5, 10, 33.3, 51, 66.6, 90, 95, 99, 99.9, 99.99};

// Decision: how to store the counts. Records n values from lo to hi, every size as likely as every other (so as many
// between 1,000 and 2,000 as between 1,000,000 and 2,000,000), and reports what the histogram cost.
static void measure(const std::string& name, std::uint64_t seed, std::size_t n, double lo, double hi) {
    std::mt19937_64 rng(seed);
    Ref ref;
    ref.v.reserve(n);
    for (std::size_t i = 0; i < n; ++i) {
        const double share = (double)(rng() >> 11) / 9007199254740992.0;
        ref.add((std::uint64_t)(lo * std::pow(hi / lo, share)));
    }
    const long long before = heap::live.load();
    heap::peak = before;
    bus::Histogram hist;
    const long long made = heap::calls.load();
    for (auto x : ref.v) hist.record(x);
    const long long calls = heap::calls.load() - made;
    const long long bytes = heap::peak.load() - before + (long long)sizeof(bus::Histogram);
    ref.sort();
    check_basics("Histogram, " + h::S(n) + " values", hist, ref);
    double worst = 0;
    for (double p = 0; p <= 100; p += 0.125) {
        const double want = (double)ref.expect(p, true)[0], got = (double)hist.percentile(p);
        worst = std::max(worst, std::fabs(got - want) / want * 100);
    }
    for (double p : {99.9, 99.99}) {
        double best = 1e300;
        for (auto w : ref.expect(p, false)) best = std::min(best, std::fabs((double)hist.percentile(p) - (double)w) / (double)w * 100);
        worst = std::max(worst, best);
    }
    h::cost(name + " bytes", bytes);
    h::cost(name + " error", worst);
    h::cost(name + " calls", calls);
}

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

    h::begin("the ranks: random sets of values that are far apart, from 1 to 2^40", 20);
    for (int round = 0; round < 80; ++round) {
        const std::uint64_t step = 3 + rng() % 6;  // 3^k, 4^k ... 8^k: every value is at least 3 times the one before
        std::vector<std::uint64_t> values;
        for (std::uint64_t x = 1; x <= (std::uint64_t(1) << 40); x *= step) values.push_back(x);
        if (round % 4 == 0) values.push_back(std::uint64_t(1) << 40);
        if (values.back() < values[values.size() - 2] * 5 / 2) values.erase(values.end() - 2);
        const std::size_t n = 1 + rng() % (round < 40 ? 12 : 3000);
        Histogram hist;
        Ref ref;
        for (std::size_t i = 0; i < n; ++i) {
            const std::uint64_t x = values[rng() % values.size()];
            hist.record(x);
            ref.add(x);
        }
        ref.sort();
        const std::string what = "Histogram, set " + h::S(round + 1);
        check_basics(what, hist, ref);
        for (double p : kStrictP) check_pct(what, hist, ref, p, true);
        for (double p : kOtherP) check_pct(what, hist, ref, p, false);
        for (int k = 0; k < 6; ++k) check_pct(what, hist, ref, (double)(rng() % 100000) / 1000.0, false);
    }

    h::begin("the costs: 10,000 values on a quiet topic, then 1,000,000 values on a wild one", 40);
    measure("quiet", seed, 10000, 200, 2000);
    measure("wild", seed + 1, 1000000, 1000, 1099511627776.0);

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


# Decision: how a histogram stores its counts.
BYTES_LIMIT = 32 * 1024  # 64 MB for the histograms of 2,000 topics
ERROR_LIMIT = 2.5        # percent: two answers, each this far off, still show a change of 5 percent
CALLS_LIMIT = 100        # one heap call in 10,000 records


def fewest_bytes(count, low, high):
    """The floor. Answers within ERROR_LIMIT of values from low to high need this many places, and the counts of all
    places but one can each be anything from 0 to count / places, so each needs that many bits."""
    off = ERROR_LIMIT / 100
    places = math.floor(math.log(high / low) / math.log((1 + off) / (1 - off)))
    return math.floor((places - 1) * math.log2(count / places + 1) / 8)


def run(ctx):
    infos = kit.run_harness(ctx, kit.COUNT_HEAP + BODY, "the Histogram test program", "bus::Histogram and bus::now_ns()",
                            timeout=70)
    cost = kit.costs(infos)
    loads = (("quiet", "quiet topic, 10,000 values", 10000, 200, 2000),
             ("wild", "wild topic, 1,000,000 values", 1000000, 1000, 2 ** 40))
    for name, shown, count, low, high in loads:
        # the floor holds for designs that keep the error limit; one that does not can do with fewer bytes
        floor = fewest_bytes(count, low, high) if cost[name + " error"] <= ERROR_LIMIT else None
        ctx.measure(f"memory ({shown})", cost[name + " bytes"], "bytes", floor, BYTES_LIMIT,
                    think="Count every byte: how many counters are there, how wide is each, and what else do they need?")
        ctx.measure(f"largest error ({shown})", cost[name + " error"], "percent", None, ERROR_LIMIT,
                    think="How far can a value be from the answer you give for it, and at which percentile is it worst?")
    ctx.measure("heap calls while recording (wild topic)", cost["wild calls"], "calls", None, CALLS_LIMIT,
                think="When does recording a value ask for memory, and how often can that happen in a million records?")
