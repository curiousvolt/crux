"""Stage 8: slow. What a subscriber loses when it reads too slowly."""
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
static std::string shorten(const std::string& s) {
    std::string out;
    for (std::size_t i = 0; i < s.size() && i < 16; ++i) {
        unsigned char c = (unsigned char)s[i];
        if (c >= 32 && c < 127) out += (char)c; else { char b[8]; std::snprintf(b, sizeof b, "\\x%02x", c); out += b; }
    }
    if (s.size() > 16) out += "... (" + std::to_string(s.size()) + " bytes)";
    return out;
}
// payload: 8 bytes with i, then 0..max_tail bytes that anyone can work out from i
static std::string idx_payload(std::uint64_t i, std::size_t max_tail) {
    std::size_t n = (std::size_t)((i * 2654435761ull) % (max_tail + 1));
    std::string s(8 + n, '\0');
    std::memcpy(&s[0], &i, 8);
    for (std::size_t j = 0; j < n; ++j) s[8 + j] = (char)((i * 31 + j * 7) & 0xFF);
    return s;
}
static std::uint64_t idx_of(const std::string& s) {
    std::uint64_t i = 0;
    if (s.size() >= 8) std::memcpy(&i, s.data(), 8);
    return i;
}
static void expect_msg(const std::string& what, bus::Subscriber& s, const std::string& want) {
    std::string got = "(not touched)";
    bool ok = s.try_receive(got);
    h::expect(ok, what + ": try_receive(out)", "true, with a message of " + h::S(want.size()) + " bytes", "false (nothing to receive)");
    h::expect(got == want, what + ": the payload that try_receive(out) put into out (messages that are received must be complete)", shorten(want), shorten(got));
}

// Reads one subscriber and checks the rules that hold for every policy: messages come complete, in order, once.
struct Reader {
    bus::Subscriber& s;
    std::string name;
    std::size_t max_tail;
    std::uint64_t got = 0, next = 0;  // messages received; the smallest number that may come now
    std::string out{};
    bool step() {
        if (!s.try_receive(out)) return false;
        const std::uint64_t i = idx_of(out);
        if (out != idx_payload(i, max_tail)) h::fail(name + ": a message it received must be one that was published, complete and unchanged", "message number " + h::S(i) + " as it was published", shorten(out));
        if (i < next) h::fail(name + ": messages must arrive in the order they were published, each at most once", "a message with a number of " + h::S(next) + " or more", "message number " + h::S(i));
        next = i + 1;
        ++got;
        return true;
    }
    void drain() { while (step()) {} }
    void settle(std::uint64_t published) {
        h::expect_eq(name + ": once it has read everything that was left, messages received plus dropped() must be the messages published on its topic (" + h::S(got) + " received, dropped() is " + h::S(s.dropped()) + ")", published, got + s.dropped());
    }
};

// Decision: what a slow subscriber loses. The feed sends 10,000 messages a second, so 1 message is 0.1 milliseconds.
constexpr std::size_t kRing = 1 << 16;
constexpr std::size_t kPayload = 56;
static std::string feed(std::uint64_t i) {
    std::string s(kPayload, (char)('a' + i % 26));
    std::memcpy(&s[0], &i, 8);
    return s;
}
static std::uint64_t take(bus::Subscriber& s, std::string& out, const std::string& what) {
    h::expect(s.try_receive(out), what + ": try_receive(out) after messages were published", "true: something to read", "false");
    const std::uint64_t i = idx_of(out);
    if (out != feed(i)) h::fail(what + ": a message must arrive complete and unchanged", "message number " + h::S(i) + " as it was published", shorten(out));
    return i;
}
// The subscriber does not read while n messages are published. Then it reads all that is left.
static void pause(const std::string& name, std::uint64_t n) {
    bus::Bus b(kRing);
    auto s = b.subscribe("prices");
    for (std::uint64_t i = 0; i < n; ++i) b.publish("prices", feed(i));
    std::string out;
    const std::string what = "a subscriber that did not read while " + h::S(n) + " messages were published";
    const std::uint64_t first = take(s, out, what);
    std::uint64_t got = 1;
    while (s.try_receive(out)) ++got;
    h::expect_eq(what + ": messages received plus dropped()", n, got + s.dropped());
    h::cost(name + " lost", (long long)(n - got));
    h::cost(name + " age", (long long)(n - 1 - first));
}
// The subscriber reads 4 messages in the time in which 5 are published.
static void overload(std::uint64_t n) {
    bus::Bus b(kRing);
    auto s = b.subscribe("prices");
    std::string out;
    std::uint64_t next = 0, reads = 0, holes = 0, age = 0;
    for (std::uint64_t i = 0; i < n; ++i) {
        b.publish("prices", feed(i));
        if (i % 5 == 4) continue;
        const std::uint64_t got = take(s, out, "a subscriber that reads 4 messages in the time in which 5 are published");
        if (i >= n / 5) {  // the ring is full by now
            ++reads;
            holes += got != next;
            age += i - got;
        }
        next = got + 1;
    }
    h::cost("overload age", (double)age / (double)reads);
    h::cost("overload holes", (long long)holes);
}

static void body(std::uint64_t seed) {
    using namespace bus;
    std::mt19937_64 rng(seed);

    h::begin("a subscriber that never reads: Bus(1024), 200 messages of 100 bytes, one slow and one fast subscriber on the same topic", 15);
    {
        Bus b(1024);
        auto slow = b.subscribe("t");
        auto fast = b.subscribe("t");
        h::expect_eq("dropped() of a new subscriber", (std::uint64_t)0, slow.dropped());
        Reader late{slow, "the slow subscriber", 100}, quick{fast, "the fast subscriber", 100};
        for (int i = 0; i < 200; ++i) {
            const std::string p = idx_payload(i, 100);
            const std::uint64_t before = slow.dropped();
            const std::size_t r = b.publish("t", p);
            h::expect(r == 1 || r == 2, "publish number " + h::S(i + 1) + " with a slow subscriber that never reads and a fast one that reads at once: the number of subscribers whose ring took the message", "1 or 2 (always the fast one, and the slow one if its ring took it)", h::S(r));
            h::expect(r == 2 || slow.dropped() > before, "publish number " + h::S(i + 1) + " returned 1, so the slow subscriber did not get this message: its dropped()", "more than " + h::S(before), h::S(slow.dropped()));
            expect_msg("the fast subscriber, message number " + h::S(i + 1) + " (other subscribers being full must not matter)", fast, p);
        }
        h::expect_eq("the fast subscriber's dropped() (it kept up, so nothing was lost for it)", (std::uint64_t)0, fast.dropped());
        h::expect(slow.dropped() > 150, "dropped() of a subscriber with a 1024 byte ring that never read any of 200 messages", "more than 150", h::S(slow.dropped()));
        late.drain();
        h::expect(late.got >= 1, "messages the slow subscriber can still read afterwards", "at least 1", "0");
        late.settle(200);
        const std::uint64_t lost = slow.dropped();
        h::expect_eq("publish after the slow subscriber emptied its ring", (std::size_t)2, b.publish("t", idx_payload(200, 100)));
        expect_msg("the slow subscriber after it emptied its ring and another message came", slow, idx_payload(200, 100));
        expect_msg("the fast subscriber", fast, idx_payload(200, 100));
        h::expect_eq("the slow subscriber's dropped(): a message that fits into an empty ring is not lost", lost, slow.dropped());
        (void)quick;
    }

    h::begin("messages that can never be sent: too big for the ring, too big for the rules, or on a bad topic", 10);
    {
        Bus b(1024);
        auto s = b.subscribe("t");
        h::expect_eq("publish of a small message", (std::size_t)1, b.publish("t", idx_payload(0, 0)));
        h::expect_eq("publish of a 5000 byte message on a Bus(1024): it can never fit", (std::size_t)0, b.publish("t", std::string(5000, 'x')));
        h::expect(s.dropped() >= 1, "dropped() after a message that is bigger than the ring", "1 or more", h::S(s.dropped()));
        const std::uint64_t lost = s.dropped();
        b.publish("t", std::string(65537, 'x'));
        b.publish("bad topic", "x");
        b.publish("other", "x");
        h::expect_eq("dropped() after a payload over 65536 bytes, an invalid topic and a topic it did not subscribe to (none of them is a message for this subscriber)", lost, s.dropped());
    }

    h::begin("random sizes, one subscriber reading only now and then: everything is either received or counted", 15);
    {
        Bus b(2048);
        auto slow = b.subscribe("t");
        auto fast = b.subscribe("t");
        Reader late{slow, "the slow subscriber", 300};
        const std::uint64_t n = 30000;
        for (std::uint64_t i = 0; i < n; ++i) {
            const std::string p = idx_payload(i, 300);
            b.publish("t", p);
            expect_msg("the fast subscriber, message number " + h::S(i + 1), fast, p);
            if (rng() % 9 == 0) {
                for (std::uint64_t k = rng() % 12; k > 0; --k) late.step();
            }
            if (rng() % 500 == 0) {
                late.drain();
                late.settle(i + 1);
            }
        }
        late.drain();
        late.settle(n);
        h::expect(slow.dropped() > 0, "dropped() of a subscriber that read only now and then (the test is meant to fill its ring)", "some", "0");
        h::expect_eq("the fast subscriber's dropped()", (std::uint64_t)0, fast.dropped());
    }

    h::begin("publish never waits: a million messages into a subscriber that never reads", 8);
    {
        Bus b(256);
        auto stuck = b.subscribe("t");
        const std::uint64_t n = 1000000;
        for (std::uint64_t i = 0; i < n; ++i) b.publish("t", idx_payload(i, 30));
        Reader late{stuck, "the stuck subscriber", 30};
        late.drain();
        late.settle(n);
    }

    h::begin("a stuck subscriber does not hurt a busy one: 100000 messages, the fast subscriber on its own thread", 20);
    {
        Bus b(1 << 14);
        auto stuck = b.subscribe("t");
        auto fast = b.subscribe("t");
        const std::uint64_t msgs = 100000;
        std::atomic<std::uint64_t> consumed{0};
        std::atomic<int> gate{0};
        std::thread reader([&] {
            h::start_gate(gate, 2);
            for (std::uint64_t i = 0; i < msgs; ++i) {
                std::string got;
                h::Backoff bo;
                while (!fast.try_receive(got)) bo();
                std::string want = idx_payload(i, 100);
                if (got != want) h::fail("the fast subscriber thread, message number " + h::S(i) + " while another subscriber's ring is full", shorten(want), shorten(got));
                consumed.store(i + 1, std::memory_order_release);
            }
        });
        h::start_gate(gate, 2);
        for (std::uint64_t i = 0; i < msgs; ++i) {
            h::Backoff bo;
            while (i - consumed.load(std::memory_order_acquire) >= 20) bo();
            const std::size_t r = b.publish("t", idx_payload(i, 100));
            if (r < 1 || r > 2) h::fail("publish number " + h::S(i) + " with a subscriber that keeps up and one that never reads: the number whose ring took it", "1 or 2", h::S(r));
        }
        reader.join();
        h::expect_eq("the fast subscriber's dropped()", (std::uint64_t)0, fast.dropped());
        Reader late{stuck, "the stuck subscriber", 100};
        late.drain();
        late.settle(msgs);
    }

    h::begin("a slow reader on its own thread, while the publisher never stops: what it gets is whole and in order", 25);
    for (int round = 0; round < 3; ++round) {
        Bus b(512);
        auto slow = b.subscribe("t");
        const std::uint64_t msgs = 400000;
        std::atomic<bool> done{false};
        Reader late{slow, "a reader on its own thread, slower than the publisher", 60};
        std::thread reader([&] {
            for (;;) {
                const bool was_done = done.load(std::memory_order_acquire);
                if (late.step()) {
                    if (round == 0 && late.got % 64 == 0) std::this_thread::sleep_for(std::chrono::microseconds(200));
                } else if (was_done) {
                    break;
                }
            }
        });
        for (std::uint64_t i = 0; i < msgs; ++i) b.publish("t", idx_payload(i, 60));
        done.store(true, std::memory_order_release);
        reader.join();
        late.settle(msgs);
    }

    h::begin("the costs: a short pause, a long pause, and a reader that is always too slow", 20);
    pause("short", 1400);
    pause("long", 20000);
    overload(50000);
    h::end_check();
}
"""

# Decision: what to lose when a subscriber is too slow. Messages are also the clock: 10,000 are published a second.
RING, PAYLOAD = 1 << 16, 56
SHORT, LONG = 1400, 20000  # messages published while the subscriber does not read
LOST_LIMIT = SHORT // 2    # the chart needs every second price of a short pause
AGE_LIMIT = 2000           # a price on the screen may be 0.2 seconds old


def run(ctx):
    infos = kit.run_harness(ctx, BODY, "the slow subscriber test program", "bus::Bus with subscribers that do not read",
                            timeout=90)
    cost = kit.costs(infos)
    ctx.measure(f"lost in a short pause ({SHORT:,} published)", cost["short lost"], "messages", SHORT - RING // PAYLOAD,
                LOST_LIMIT, think="The pause is a little longer than the ring. How many messages did your rule throw "
                                  "away, and how many had to go?")
    ctx.measure(f"age of the first message read after a long pause ({LONG:,} published)", cost["long age"], "messages",
                None, AGE_LIMIT, think="Which messages are still in the ring when the subscriber comes back?")
    ctx.measure("average age, reader at 4/5 of the speed", cost["overload age"], "messages", None, AGE_LIMIT,
                think="How many messages lie in front of a new one, and how long does the reader need for them?")
    ctx.measure("holes, reader at 4/5 of the speed", cost["overload holes"], "holes", 1, None)
