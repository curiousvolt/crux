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
static std::string rand_bytes(std::mt19937_64& rng, std::size_t n) {
    std::string s(n, '\0');
    for (auto& c : s) c = (char)(rng() & 0xFF);
    return s;
}
static std::string shorten(const std::string& s) {
    std::string out;
    for (std::size_t i = 0; i < s.size() && i < 24; ++i) {
        unsigned char c = (unsigned char)s[i];
        if (c >= 32 && c < 127) out += (char)c; else { char b[8]; std::snprintf(b, sizeof b, "\\x%02x", c); out += b; }
    }
    if (s.size() > 24) out += "... (" + std::to_string(s.size()) + " bytes)";
    return out;
}
// Message i has a size and bytes that anyone can work out from i alone.
static std::string det_payload(std::uint64_t i, std::size_t max_size) {
    std::size_t n = (std::size_t)((i * 2654435761ull) % (max_size + 1));
    std::string s(n, '\0');
    for (std::size_t j = 0; j < n; ++j) s[j] = (char)((i * 31 + j * 7 + (j >> 3)) & 0xFF);
    return s;
}
static void expect_msg(const std::string& what, bus::Subscriber& s, const std::string& want) {
    std::string got = "(not touched)";
    bool ok = s.try_receive(got);
    h::expect(ok, what + ": try_receive(out)", "true, with the message " + shorten(want), "false (nothing to receive)");
    h::expect(got == want, what + ": the payload that try_receive(out) put into out", shorten(want), shorten(got));
}
static void expect_none(const std::string& what, bus::Subscriber& s) {
    std::string got = "(not touched)";
    bool ok = s.try_receive(got);
    h::expect(!ok, what + ": try_receive(out) when nothing was sent to this subscriber", "false", "true, with the payload " + shorten(got));
}

static void body(std::uint64_t seed) {
    using namespace bus;
    std::mt19937_64 rng(seed);

    h::begin("one subscriber: publish(\"prices\", \"hello\") reaches 1 subscriber, try_receive gives \"hello\", then there is nothing more");
    {
        Bus b(1 << 16);
        auto s = b.subscribe("prices");
        expect_none("a new subscriber", s);
        h::expect_eq("publish(\"prices\", \"hello\") with one subscriber on \"prices\" (the number of subscribers reached)", (std::size_t)1, b.publish("prices", "hello"));
        expect_msg("after publish(\"prices\", \"hello\")", s, "hello");
        expect_none("after the only message was received", s);
        h::expect_eq("publish(\"nobody\", \"x\") on a topic with no subscribers", (std::size_t)0, b.publish("nobody", "x"));
    }

    h::begin("topics match exactly, and every subscriber of a topic gets its own copy");
    {
        Bus b(1 << 16);
        auto ab = b.subscribe("a.b");
        auto ab2 = b.subscribe("a.b");
        auto ab3 = b.subscribe("a.b");
        auto a = b.subscribe("a");
        auto abc = b.subscribe("a.b.c");
        auto upper = b.subscribe("A.B");
        h::expect_eq("publish(\"a.b\", \"1\") with 3 subscribers on \"a.b\" (and others on \"a\", \"a.b.c\" and \"A.B\")", (std::size_t)3, b.publish("a.b", "1"));
        h::expect_eq("publish(\"a\", \"2\") with 1 subscriber on \"a\"", (std::size_t)1, b.publish("a", "2"));
        h::expect_eq("publish(\"a.b.c\", \"3\") with 1 subscriber on \"a.b.c\"", (std::size_t)1, b.publish("a.b.c", "3"));
        h::expect_eq("publish(\"a.\", \"4\") (no subscriber has exactly that topic)", (std::size_t)0, b.publish("a.", "4"));
        h::expect_eq("publish(\"a.b.\", \"4\") (no subscriber has exactly that topic)", (std::size_t)0, b.publish("a.b.", "4"));
        h::expect_eq("publish(\"A.b\", \"5\") (topics are case sensitive)", (std::size_t)0, b.publish("A.b", "5"));
        expect_msg("subscriber 1 of 3 on \"a.b\"", ab, "1");
        expect_msg("subscriber 2 of 3 on \"a.b\"", ab2, "1");
        expect_msg("subscriber 3 of 3 on \"a.b\"", ab3, "1");
        expect_none("subscriber 1 on \"a.b\" (only one message was published to it)", ab);
        expect_msg("subscriber on \"a\"", a, "2");
        expect_none("subscriber on \"a\" (it must not get messages for \"a.b\" or \"a.b.c\")", a);
        expect_msg("subscriber on \"a.b.c\"", abc, "3");
        expect_none("subscriber on \"a.b.c\"", abc);
        expect_none("subscriber on \"A.B\"", upper);
    }

    h::begin("topic rules: 1 to 64 characters from A-Za-z0-9_.-; anything else is refused with 0 and nothing is sent");
    {
        Bus b(1 << 16);
        auto watcher = b.subscribe("ok");
        std::string all = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_.";  // 64 characters
        h::expect_eq("length of the test topic made of 64 allowed characters", (std::size_t)64, all.size());
        auto s64 = b.subscribe(all);
        h::expect_eq("publish with a 64 character topic (the longest allowed) made of every allowed character", (std::size_t)1, b.publish(all, "long"));
        expect_msg("subscriber on the 64 character topic", s64, "long");
        auto s1 = b.subscribe("-");
        h::expect_eq("publish with the 1 character topic \"-\"", (std::size_t)1, b.publish("-", "dash"));
        expect_msg("subscriber on \"-\"", s1, "dash");
        std::vector<std::string> bad = {"", std::string(65, 'a'), std::string(200, 'x'), "has space", "tab\there", "slash/x", "colon:x", "star*",
                                         "new\nline", "caf\xC3\xA9", std::string("nul\0byte", 8), "a+b", "a,b", "a#", "q?", "a b.c"};
        // A subscriber on an invalid topic exists but never receives anything, so a bus that skips the
        // topic check is caught: it would deliver to these.
        std::vector<Subscriber> bad_subs;
        for (auto& t : bad) bad_subs.push_back(b.subscribe(t));
        for (std::size_t i = 0; i < bad.size(); ++i) {
            const std::string& t = bad[i];
            std::string shown = shorten(t);
            h::expect_eq("publish with the invalid topic \"" + shown + "\" (it has " + h::S(t.size()) + " characters), after subscribe(\"" + shown + "\"), returns the number of subscribers reached (nothing is sent)", (std::size_t)0, b.publish(t, "x"));
            expect_none("the subscriber made by subscribe(\"" + shown + "\") (an invalid topic: it never receives anything)", bad_subs[i]);
        }
        expect_none("the subscriber on \"ok\" after publishes with invalid topics", watcher);
        h::expect_eq("publish(\"ok\", \"fine\") after the invalid publishes", (std::size_t)1, b.publish("ok", "fine"));
        expect_msg("the subscriber on \"ok\"", watcher, "fine");
    }

    h::begin("payload sizes: 0 to 65536 bytes are sent, 65537 and more are refused; every byte value survives");
    {
        Bus b(1 << 20);
        auto s = b.subscribe("p");
        for (std::size_t n : {(std::size_t)0, (std::size_t)1, (std::size_t)255, (std::size_t)256, (std::size_t)4093, (std::size_t)65535, (std::size_t)65536}) {
            std::string payload = n == 0 ? std::string() : rand_bytes(rng, n);
            h::expect_eq("publish(\"p\", payload of " + h::S(n) + " bytes) with one subscriber", (std::size_t)1, b.publish("p", payload));
            std::string got = "(not touched)";
            bool ok = s.try_receive(got);
            h::expect(ok, "try_receive after a payload of " + h::S(n) + " bytes was published", "true", "false");
            h::expect(got == payload, "the payload of " + h::S(n) + " bytes that came out of try_receive (random bytes, some of them 0)", "the same " + h::S(n) + " bytes that were published", "something else, " + h::S(got.size()) + " bytes long, starting " + shorten(got));
        }
        for (std::size_t n : {(std::size_t)65537, (std::size_t)70000, (std::size_t)200000}) {
            h::expect_eq("publish(\"p\", payload of " + h::S(n) + " bytes) (more than 65536 is refused)", (std::size_t)0, b.publish("p", std::string(n, 'z')));
            expect_none("after the refused payload of " + h::S(n) + " bytes", s);
        }
        std::string every;
        for (int c = 0; c < 256; ++c) every.push_back((char)c);
        every += every;
        h::expect_eq("publish a payload with every byte value 0..255 twice", (std::size_t)1, b.publish("p", every));
        expect_msg("every byte value 0..255 twice (the payload may contain 0 bytes)", s, every);
        h::expect_eq("publish a payload of ten 0 bytes", (std::size_t)1, b.publish("p", std::string(10, '\0')));
        expect_msg("a payload of ten 0 bytes", s, std::string(10, '\0'));
    }

    h::begin("the byte ring is rounded up to a power of two: Bus(600) and Bus(1000) take payloads of 800 and 900 bytes");
    {
        Bus b(600);
        auto s = b.subscribe("r");
        std::string p = rand_bytes(rng, 800);
        h::expect_eq("Bus b(600); publish of an 800 byte payload (600 bytes is rounded up to 1024)", (std::size_t)1, b.publish("r", p));
        expect_msg("the 800 byte payload from Bus(600)", s, p);
        Bus b2(1000);
        auto s2 = b2.subscribe("r");
        std::string q = rand_bytes(rng, 900);
        h::expect_eq("Bus b(1000); publish of a 900 byte payload (1000 bytes is rounded up to 1024)", (std::size_t)1, b2.publish("r", q));
        expect_msg("the 900 byte payload from Bus(1000)", s2, q);
    }

    h::begin("wrapping: messages of random sizes go round a small ring (Bus(4096)) hundreds of times, three subscribers", 20);
    {
        Bus b(4096);
        auto s1 = b.subscribe("w");
        auto s2 = b.subscribe("w");
        auto s3 = b.subscribe("other");
        std::deque<std::string> sent;
        std::size_t inflight = 0;
        for (int i = 0; i < 40000; ++i) {
            std::size_t n = rng() % 301;
            if (rng() % 10 == 0) n = rng() % 5;
            std::string p = rand_bytes(rng, n);
            if (inflight + n > 900 || sent.size() >= 6) {
                // read everything out
                while (!sent.empty()) {
                    expect_msg("message number " + h::S(i) + " region, subscriber 1 (messages of different sizes sharing one ring, wrapping at the end)", s1, sent.front());
                    expect_msg("message number " + h::S(i) + " region, subscriber 2", s2, sent.front());
                    sent.pop_front();
                }
                expect_none("subscriber 1 once all messages were read", s1);
                inflight = 0;
            }
            h::expect_eq("publish number " + h::S(i) + " (payload of " + h::S(n) + " bytes) on a Bus(4096) with room, 2 subscribers on the topic", (std::size_t)2, b.publish("w", p));
            sent.push_back(p);
            inflight += n;
            if (i % 5 == 0) b.publish("other", "x");
            if (i % 5 == 0) expect_msg("the \"other\" subscriber", s3, "x");
        }
    }

    h::begin("threads: 1 publisher and 3 subscribers on their own threads, 20000 messages of 0 to 200 bytes", 20);
    {
        Bus b(1 << 23);
        const std::uint64_t msgs = 20000;
        std::vector<Subscriber> subs;
        for (int i = 0; i < 3; ++i) subs.push_back(b.subscribe("t"));
        std::vector<std::thread> ts;
        std::atomic<int> gate{0};
        for (int s = 0; s < 3; ++s)
            ts.emplace_back([&, s] {
                h::start_gate(gate, 4);
                for (std::uint64_t i = 0; i < msgs; ++i) {
                    std::string got;
                    h::Backoff bo;
                    while (!subs[s].try_receive(got)) bo();
                    std::string want = det_payload(i, 200);
                    if (got != want) h::fail("subscriber thread " + h::S(s) + ": message number " + h::S(i) + " (messages must arrive complete and in order)", shorten(want), shorten(got));
                }
            });
        h::start_gate(gate, 4);
        for (std::uint64_t i = 0; i < msgs; ++i) {
            std::size_t r = b.publish("t", det_payload(i, 200));
            if (r != 3) h::fail("publish number " + h::S(i) + " on a Bus(8 MB) with 3 subscribers that are keeping up", "3", h::S(r));
        }
        for (auto& t : ts) t.join();
    }

    h::begin("threads and wrapping: 200000 messages go round a Bus(16384) with 2 subscriber threads, the publisher never gets more than 40 messages ahead", 25);
    {
        Bus b(1 << 14);
        const std::uint64_t msgs = 200000;
        std::vector<Subscriber> subs;
        for (int i = 0; i < 2; ++i) subs.push_back(b.subscribe("t"));
        std::atomic<std::uint64_t> consumed[2] = {{0}, {0}};
        std::vector<std::thread> ts;
        std::atomic<int> gate{0};
        for (int s = 0; s < 2; ++s)
            ts.emplace_back([&, s] {
                h::start_gate(gate, 3);
                for (std::uint64_t i = 0; i < msgs; ++i) {
                    std::string got;
                    h::Backoff bo;
                    while (!subs[s].try_receive(got)) bo();
                    std::string want = det_payload(i, 100);
                    if (got != want) h::fail("subscriber thread " + h::S(s) + ": message number " + h::S(i) + " on a small ring that wraps again and again", shorten(want), shorten(got));
                    consumed[s].store(i + 1, std::memory_order_release);
                }
            });
        h::start_gate(gate, 3);
        for (std::uint64_t i = 0; i < msgs; ++i) {
            h::Backoff bo;
            while (i - std::min(consumed[0].load(std::memory_order_acquire), consumed[1].load(std::memory_order_acquire)) >= 40) bo();
            std::size_t r = b.publish("t", det_payload(i, 100));
            if (r != 2) h::fail("publish number " + h::S(i) + " on a Bus(16384) when the subscribers are at most 40 messages behind (about 4 KB, a quarter of the ring)", "2", h::S(r));
        }
        for (auto& t : ts) t.join();
    }
    h::end_check();
}
"""


def run(ctx):
    kit.run_harness(ctx, BODY, "the Bus test program", "bus::Bus, bus::Subscriber and topics", timeout=60)
