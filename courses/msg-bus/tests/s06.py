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
struct Item {
    std::uint64_t a, b;
};
static Item make_item(std::uint64_t i) { return Item{i, ~i}; }

template <std::size_t N>
static void fanout(const std::string& what, int subs, std::uint64_t msgs, bool one_slow, double limit) {
    h::begin(what, limit);
    auto b = std::make_unique<bus::Broadcast<Item, N>>();
    std::mutex sub_mu;
    std::atomic<int> subscribed{0};
    std::atomic<bool> go{false};
    std::vector<std::thread> threads;
    for (int s = 0; s < subs; ++s)
        threads.emplace_back([&, s] {
            using Cursor = typename bus::Broadcast<Item, N>::Cursor;
            std::unique_ptr<Cursor> holder;
            {
                std::lock_guard<std::mutex> lk(sub_mu);
                holder.reset(new Cursor(b->subscribe()));
            }
            auto& cur = *holder;
            subscribed.fetch_add(1);
            h::Backoff w;
            while (!go.load()) w();
            for (std::uint64_t i = 0; i < msgs; ++i) {
                std::optional<Item> v;
                h::Backoff bo;
                while (!(v = cur.try_next())) bo();
                if (v->a != i || v->b != ~i)
                    h::fail(what + ": subscriber number " + h::S(s) + " read message number " + h::S(i) + " (every subscriber must see every message, in order)",
                            "{" + h::S(i) + "," + h::S(~i) + "}", "{" + h::S(v->a) + "," + h::S(v->b) + "}");
                if (one_slow && s == 0 && i % 20000 == 19999) std::this_thread::sleep_for(std::chrono::milliseconds(2));
            }
            auto extra = cur.try_next();
            if (extra) h::fail(what + ": subscriber number " + h::S(s) + " asked for one more message after all " + h::S(msgs) + " were read", "empty (no value)", "a message with a=" + h::S(extra->a));
        });
    {
        h::Backoff w;
        while (subscribed.load() < subs) w();
    }
    go = true;
    for (std::uint64_t i = 0; i < msgs; ++i) {
        Item it = make_item(i);
        h::Backoff bo;
        while (!b->try_publish(it)) bo();
    }
    for (auto& t : threads) t.join();
}

// Writing this type into a slot is slow. A publisher that shows a message before the slot is written
// then gets caught every time, not only when a thread happens to read inside a tiny window.
struct SlowWrite {
    std::uint64_t v = 0;
    SlowWrite() = default;
    explicit SlowWrite(std::uint64_t x) : v(x) {}
    SlowWrite(const SlowWrite& o) : v(o.v) {}
    SlowWrite& operator=(const SlowWrite& o) {
        std::this_thread::sleep_for(std::chrono::milliseconds(30));
        v = o.v;
        return *this;
    }
};

static void slow_write() {
    h::begin("a subscriber never sees a message before it is fully written (the type takes 30 ms to copy into a slot)", 20);
    auto b = std::make_unique<bus::Broadcast<SlowWrite, 4>>();
    auto cur = b->subscribe();
    std::thread reader([&] {
        for (std::uint64_t i = 1; i <= 6; ++i) {
            std::optional<SlowWrite> got;
            h::Backoff bo;
            while (!(got = cur.try_next())) bo();
            if (got->v != i)
                h::fail("slow write: message number " + h::S(i) + " was read before try_publish had finished writing it", h::S(i), h::S(got->v));
        }
    });
    for (std::uint64_t i = 1; i <= 6; ++i) {
        const SlowWrite m{i};
        h::Backoff bo;
        while (!b->try_publish(m)) bo();
    }
    reader.join();
}

static void body(std::uint64_t seed) {
    using namespace bus;
    std::mt19937_64 rng(seed);
    (void)rng;

    h::begin("layout: the published counter and each subscriber's counter have a 64-byte cache line of their own", 10);
    h::expect(alignof(Broadcast<int, 4>) >= 64, "alignof(bus::Broadcast<int, 4>) (the counters are aligned to 64 bytes)", ">= 64", h::S(alignof(Broadcast<int, 4>)));
    h::end_check();
    h::g_always_yield = true;

    h::begin("single thread: Broadcast<int, 8> with 3 subscribers; try_publish says no when the slowest is 8 messages behind");
    {
        Broadcast<int, 8> b;
        auto c1 = b.subscribe();
        auto c2 = b.subscribe();
        auto c3 = b.subscribe();
        h::expect_eq("try_next() on a new subscriber before anything was published", false, c1.try_next().has_value());
        for (int i = 0; i < 8; ++i) h::expect_eq("try_publish(" + h::S(i) + ") as message number " + h::S(i + 1) + " with 3 subscribers who have read nothing (room for 8)", true, b.try_publish(i));
        h::expect_eq("try_publish(8) when the slowest of 3 subscribers is 8 messages behind", false, b.try_publish(8));
        for (int i = 0; i < 8; ++i) h::expect_eq("subscriber 1: try_next() number " + h::S(i + 1), i, c1.try_next().value_or(-1));
        h::expect_eq("subscriber 1: try_next() after reading all 8", false, c1.try_next().has_value());
        for (int i = 0; i < 8; ++i) h::expect_eq("subscriber 2: try_next() number " + h::S(i + 1), i, c2.try_next().value_or(-1));
        h::expect_eq("try_publish(8) when subscribers 1 and 2 have read everything but subscriber 3 has read nothing (it is 8 behind)", false, b.try_publish(8));
        h::expect_eq("subscriber 3: try_next() number 1 (every subscriber sees every message)", 0, c3.try_next().value_or(-1));
        h::expect_eq("try_publish(100) after the slowest subscriber read 1 message (it is now 7 behind)", true, b.try_publish(100));
        h::expect_eq("try_publish(101) when the slowest subscriber (number 3) is 8 messages behind again", false, b.try_publish(101));
        h::expect_eq("subscriber 1: try_next() (the message published after the first 8)", 100, c1.try_next().value_or(-1));
        h::expect_eq("subscriber 2: try_next() (the message published after the first 8)", 100, c2.try_next().value_or(-1));
        for (int i = 1; i < 8; ++i) h::expect_eq("subscriber 3: try_next() number " + h::S(i + 1), i, c3.try_next().value_or(-1));
        h::expect_eq("subscriber 3: try_next() number 9", 100, c3.try_next().value_or(-1));
        h::expect_eq("subscriber 3: try_next() when it has read everything", false, c3.try_next().has_value());
        h::expect_eq("try_publish(7) when everyone has read everything", true, b.try_publish(7));
        h::expect_eq("subscriber 2: try_next() after the next publish", 7, c2.try_next().value_or(-1));
    }

    h::begin("single thread: Broadcast<int, 2> with one subscriber, 1000 rounds of publish 2 and read 2");
    {
        Broadcast<int, 2> b;
        auto c = b.subscribe();
        int next = 0, want = 0;
        for (int r = 0; r < 1000; ++r) {
            h::expect_eq("round " + h::S(r) + ": first try_publish into a Broadcast<int, 2> that was fully read", true, b.try_publish(next++));
            h::expect_eq("round " + h::S(r) + ": second try_publish", true, b.try_publish(next++));
            h::expect_eq("round " + h::S(r) + ": third try_publish when 2 messages are unread", false, b.try_publish(-1));
            h::expect_eq("round " + h::S(r) + ": try_next()", want++, c.try_next().value_or(-1));
            h::expect_eq("round " + h::S(r) + ": try_next()", want++, c.try_next().value_or(-1));
        }
    }

    h::begin("single thread: 16 subscribers on one Broadcast<int, 4>");
    {
        Broadcast<int, 4> b;
        using Cursor = Broadcast<int, 4>::Cursor;
        std::vector<std::unique_ptr<Cursor>> cs;
        for (int i = 0; i < 16; ++i) cs.emplace_back(new Cursor(b.subscribe()));
        for (int i = 0; i < 4; ++i) h::expect_eq("try_publish(" + h::S(i) + ") with 16 subscribers", true, b.try_publish(i * 5));
        h::expect_eq("try_publish(99) with 16 subscribers who read nothing", false, b.try_publish(99));
        for (int s = 0; s < 15; ++s)
            for (int i = 0; i < 4; ++i) h::expect_eq("subscriber " + h::S(s) + " (of 16): try_next() number " + h::S(i + 1), i * 5, cs[s]->try_next().value_or(-1));
        h::expect_eq("try_publish(99) while subscriber 15 (the 16th) has not read anything", false, b.try_publish(99));
        h::expect_eq("subscriber 15 (the 16th): try_next()", 0, cs[15]->try_next().value_or(-1));
        h::expect_eq("try_publish(99) once the 16th subscriber read one message", true, b.try_publish(99));
        h::expect_eq("subscriber 0: try_next() for the message published last", 99, cs[0]->try_next().value_or(-1));
    }

    slow_write();
    fanout<1024>("1 publisher thread and 1 subscriber thread: 5 million messages through Broadcast<Item, 1024>", 1, 5000000, false, 15);
    fanout<1024>("1 publisher thread and 4 subscriber threads: 2 million messages through Broadcast<Item, 1024>", 4, 2000000, false, 15);
    fanout<256>("1 publisher thread and 16 subscriber threads (each subscribing on its own thread): 300 000 messages through Broadcast<Item, 256>", 16, 300000, false, 20);
    fanout<64>("1 publisher thread and 8 subscriber threads, one of them pausing now and then: 200 000 messages through Broadcast<Item, 64>", 8, 200000, true, 20);
    h::end_check();
}
"""


def run(ctx):
    kit.run_harness(ctx, BODY, "the Broadcast test program", "bus::Broadcast<T, N> with one publisher and up to 16 subscribers", timeout=80)
