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
static void expect_none(const std::string& what, bus::Subscriber& s) {
    std::string got = "(not touched)";
    h::expect(!s.try_receive(got), what + ": try_receive(out) when nothing is left", "false", "true, with " + shorten(got));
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
        std::vector<std::string> accepted;
        for (int i = 0; i < 200; ++i) {
            std::string p = idx_payload(i, 0) + std::string(92, (char)('a' + i % 26));
            std::size_t r = b.publish("t", p);
            h::expect(r == 1 || r == 2, "publish number " + h::S(i + 1) + " (100 bytes) with a slow subscriber that never reads and a fast one that reads at once: the number of subscribers reached", "1 or 2 (the fast one always, the slow one while it has room)", h::S(r));
            if (r == 2) accepted.push_back(p);
            expect_msg("the fast subscriber, message number " + h::S(i + 1) + " (other subscribers being full must not matter)", fast, p);
        }
        std::size_t k = accepted.size();
        h::expect(k >= 4 && k <= 10, "how many of the 200 messages of 100 bytes fitted into the 1024 byte ring of a subscriber that never read", "between 4 and 10", h::S(k));
        h::expect_eq("the fast subscriber's dropped() (it kept up, so nothing was skipped for it)", (std::uint64_t)0, fast.dropped());
        h::expect_eq("the slow subscriber's dropped() after 200 messages of which " + h::S(k) + " were reached", (std::uint64_t)(200 - k), slow.dropped());
        for (std::size_t i = 0; i < k; ++i) expect_msg("the slow subscriber reading the messages that did fit, number " + h::S(i + 1), slow, accepted[i]);
        expect_none("the slow subscriber after the messages that did fit", slow);
        h::expect_eq("the slow subscriber's dropped() after it read what it had (reading does not change it)", (std::uint64_t)(200 - k), slow.dropped());
        std::string again = std::string(100, 'Z');
        h::expect_eq("publish after the slow subscriber emptied its ring: both have room again", (std::size_t)2, b.publish("t", again));
        expect_msg("the slow subscriber after it emptied its ring and another message came", slow, again);
        expect_msg("the fast subscriber", fast, again);
    }

    h::begin("random sizes, one subscriber reading only now and then: what it receives is exactly what it had room for, in order", 15);
    {
        Bus b(2048);
        auto slow = b.subscribe("t");
        auto fast = b.subscribe("t");
        std::deque<std::string> accepted;
        std::uint64_t total = 0, got_total = 0, rejected = 0;
        for (int i = 0; i < 30000; ++i) {
            std::string p = idx_payload(i, 300);
            std::size_t r = b.publish("t", p);
            ++total;
            h::expect(r == 1 || r == 2, "publish number " + h::S(i + 1) + " (" + h::S(p.size()) + " bytes), slow subscriber reading every few messages: the number of subscribers reached", "1 or 2", h::S(r));
            if (r == 2) accepted.push_back(p); else ++rejected;
            expect_msg("the fast subscriber, message number " + h::S(i + 1), fast, p);
            if (rng() % 9 == 0) {
                while (!accepted.empty()) {
                    expect_msg("the slow subscriber reading what was reached for it, around message number " + h::S(i + 1), slow, accepted.front());
                    accepted.pop_front();
                    ++got_total;
                }
                expect_none("the slow subscriber after it read everything that was reached for it", slow);
            }
        }
        while (!accepted.empty()) {
            expect_msg("the slow subscriber reading the last messages that were reached for it", slow, accepted.front());
            accepted.pop_front();
            ++got_total;
        }
        h::expect(rejected > 0, "how many of 30000 publishes did not fit for the subscriber that read only now and then (the test is meant to fill its ring)", "some", "none");
        h::expect_eq("the slow subscriber's dropped() (messages that did not fit)", rejected, slow.dropped());
        h::expect_eq("messages received plus dropped for the slow subscriber", total, got_total + slow.dropped());
        h::expect_eq("the fast subscriber's dropped()", (std::uint64_t)0, fast.dropped());
    }

    h::begin("publish never waits: a million messages into a subscriber that never reads", 8);
    {
        Bus b(256);
        auto stuck = b.subscribe("t");
        std::uint64_t reached = 0;
        const std::uint64_t n = 1000000;
        std::string payload(40, 'q');
        for (std::uint64_t i = 0; i < n; ++i) reached += b.publish("t", payload);
        h::expect(reached >= 1 && reached <= 7, "how many of 1000000 publishes of 40 bytes reached a subscriber with a 256 byte ring that never reads", "between 1 and 6", h::S(reached));
        h::expect_eq("dropped() after 1000000 publishes of which " + h::S(reached) + " were reached", n - reached, stuck.dropped());
        std::uint64_t got = 0;
        std::string out;
        while (stuck.try_receive(out)) {
            h::expect(out == payload, "a payload that the stuck subscriber finally read", shorten(payload), shorten(out));
            ++got;
        }
        h::expect_eq("messages the stuck subscriber could read afterwards", reached, got);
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
        std::uint64_t stuck_got = 0;
        for (std::uint64_t i = 0; i < msgs; ++i) {
            h::Backoff bo;
            while (i - consumed.load(std::memory_order_acquire) >= 20) bo();
            std::size_t r = b.publish("t", idx_payload(i, 100));
            if (r < 1 || r > 2) h::fail("publish number " + h::S(i) + " with a subscriber that keeps up and one that never reads: the number reached", "1 or 2", h::S(r));
            stuck_got += r - 1;
        }
        reader.join();
        h::expect_eq("the fast subscriber's dropped()", (std::uint64_t)0, fast.dropped());
        h::expect_eq("the stuck subscriber's dropped() plus the messages that reached it", msgs, stuck.dropped() + stuck_got);
        h::expect(stuck_got >= 10, "how many messages reached the stuck subscriber's 16 KB ring before it filled up", "at least 10", h::S(stuck_got));
        std::uint64_t seen = 0, last = 0;
        std::string out;
        while (stuck.try_receive(out)) {
            std::uint64_t i = idx_of(out);
            if (out != idx_payload(i, 100) || (seen && i <= last)) h::fail("a message read from the stuck subscriber afterwards (they must be complete and in order)", "an intact message with an index above " + h::S(last), shorten(out));
            last = i;
            ++seen;
        }
        h::expect_eq("messages read from the stuck subscriber afterwards", stuck_got, seen);
    }

    h::begin("a slow reader on its own thread: the publisher finishes at once and what the reader got is whole and in order", 15);
    {
        Bus b(512);
        auto slow = b.subscribe("t");
        const std::uint64_t msgs = 20000;
        std::atomic<bool> done{false};
        std::atomic<std::uint64_t> received{0};
        std::thread reader([&] {
            std::uint64_t last = 0;
            bool first = true;
            std::string out;
            for (;;) {
                bool was_done = done.load(std::memory_order_acquire);
                if (slow.try_receive(out)) {
                    std::uint64_t i = idx_of(out);
                    if (out != idx_payload(i, 60) || (!first && i <= last)) h::fail("the slow reader thread: a message it received (it must be complete and later than the one before)", "an intact message with an index above " + h::S(last), shorten(out) + " (index " + h::S(i) + ")");
                    first = false;
                    last = i;
                    received.fetch_add(1);
                    std::this_thread::sleep_for(std::chrono::microseconds(200));
                } else if (was_done) {
                    break;
                }
            }
        });
        std::uint64_t t0 = bus::now_ns();
        std::uint64_t reached = 0;
        for (std::uint64_t i = 0; i < msgs; ++i) reached += b.publish("t", idx_payload(i, 60));
        std::uint64_t took_ms = (bus::now_ns() - t0) / 1000000;
        done.store(true, std::memory_order_release);
        reader.join();
        h::expect(took_ms < 1500, "time to publish 20000 messages while the only subscriber needs 200 microseconds per message (it would need 4 seconds) - publish must never wait", "under 1500 ms", h::S(took_ms) + " ms");
        h::expect_eq("messages received plus dropped() for the slow reader", msgs, received.load() + slow.dropped());
        h::expect_eq("messages reached (the return values of publish) against messages received", reached, received.load());
    }
    h::end_check();
}
"""


def run(ctx):
    kit.run_harness(ctx, BODY, "the slow subscriber test program", "bus::Bus with subscribers that do not read", timeout=70)
