"""Stage 10: route. Publishes go to the clients subscribed to the topic."""
import importlib.util
import struct
import sys
import time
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
from crux_test import Fail  # noqa: E402

frame, publish_frame = kit.frame, kit.publish_frame


def sub(conn, *topics):
    """Subscribe and wait until the broker has handled it (see Conn.sync)."""
    for t in topics:
        conn.subscribe(t)
    conn.sync()


def got(conn, topic=None):
    return [(t, p) for t, p in conn.messages() if topic is None or t == topic]


def settle(*conns, wait=0.35):
    """Every client sends a probe to itself, so all earlier frames of that client are routed; then wait a little for
    stray deliveries."""
    for c in conns:
        c.sync()
    time.sleep(wait)


def wait_msgs(conn, n, what, timeout=8, topic=None):
    ok = conn.wait_for(lambda fr: sum(1 for k, b in fr if k == "M" and not b.startswith(b"sync.")) >= n, timeout)
    if not ok:
        raise Fail(what, f"{n} messages", f"{len(conn.messages())} messages within {timeout} seconds: "
                   + kit.clip(str([(t, kit.clip(p, 20)) for t, p in conn.messages()[:6]])))


def same(what, actual, expected):
    if actual != expected:
        raise Fail(what, kit.clip(str([(t, kit.clip(p, 30)) for t, p in expected[:8]]), 400),
                   kit.clip(str([(t, kit.clip(p, 30)) for t, p in actual[:8]]), 400) + (f" ({len(actual)} messages)" if len(actual) > 8 else ""))


# Decision: how a message waits for many subscribers.
SCREENS = 50
LARGE, SMALL = (30, 32000), (1000, 24)  # messages, payload bytes
MB = 1 << 20
MEMORY_LIMIT = 8                        # MB, for everything that waits for the 50 screens
SENDS_LIMIT = 50                        # for one screen that takes 1,000 small messages


def waiting(ctx, exe, name, count, size):
    """50 subscribers stop reading while `count` messages are published, then all of them read again. Returns the bytes
    the broker held, its calls to `new` for each message, and its sends for each subscriber."""
    topic = "prices.1"
    broker = kit.CountedBroker(ctx, exe, name)
    try:
        screens = [broker.subscriber(f"screen{i}", topic) for i in range(SCREENS)]
        publisher = broker.connect("publisher")
        publisher.sync(30)
        messages = [struct.pack("<I", i) + bytes([97 + i % 26]) * (size - 4) for i in range(count)]
        broker.phase("wait", held=screens)
        for message in messages:
            publisher.publish(topic, message)
        publisher.sync(30)
        broker.phase("read")
        for screen in screens:
            wait_msgs(screen, count, f"{SCREENS} clients did not read while {count} messages of {size} bytes were "
                                     f"published on their topic. Then they read again, and {screen.name} got")
            if [p for _, p in screen.messages()] != messages:
                raise Fail(f"After a pause of {SCREENS} clients, {screen.name} got wrong messages, or in the wrong order.",
                           f"the {count} messages of {size} bytes as they were published", "something else")
        found = broker.finish()
    finally:
        broker.kill()
    return found["wait"]["held"], found["wait"]["news"] / count, max(1, round(found["read"]["sends"] / SCREENS))


def costs(ctx):
    exe = kit.compile_counted(ctx)
    count, size = LARGE
    held, _, _ = waiting(ctx, exe, "large", count, size)
    ctx.measure(f"held for {SCREENS} subscribers, {count} messages of {size:,} bytes", held / MB, "MB", count * size / MB,
                MEMORY_LIMIT, think="How many copies of one message does your broker hold while 50 clients wait for it?")
    count, size = SMALL
    held, news, sends = waiting(ctx, exe, "small", count, size)
    ctx.measure(f"held for {SCREENS} subscribers, {count:,} messages of {size} bytes", held / MB, "MB", count * size / MB,
                MEMORY_LIMIT, think="What does your broker keep for each message and each client, besides the message?")
    ctx.measure(f"sends for each subscriber, {count:,} messages of {size} bytes", sends, "calls", 1, SENDS_LIMIT,
                think="How many bytes does your broker hand over in one call when many small messages wait?")
    ctx.measure(f"calls to new for each message of {size} bytes", news, "calls", None, None)


def run(ctx):
    rng = ctx.rng
    exe = kit.compile_main(ctx)
    broker = kit.Broker(ctx, exe)
    try:
        # 1. routing by topic, in order, to the right clients
        A, B, C, D = (broker.connect(n) for n in "ABCD")
        sub(A, "t1")
        sub(B, "t1", "t2")
        sub(C, "t2")
        sub(D)
        for topic, payload in [("t1", "m1"), ("t2", "m2"), ("t3", "m3"), ("t1", "m4"), ("t2", "m5")]:
            D.publish(topic, payload)
        settle(D, A, B, C)
        same("Client D (subscribed to nothing) published m1 and m4 on t1, m2 and m5 on t2, m3 on t3. Client A, subscribed to t1, got:",
             got(A), [("t1", b"m1"), ("t1", b"m4")])
        same("Client B (subscribed to t1 and t2) got:", got(B), [("t1", b"m1"), ("t2", b"m2"), ("t1", b"m4"), ("t2", b"m5")])
        same("Client C (subscribed to t2) got:", got(C), [("t2", b"m2"), ("t2", b"m5")])
        same("Client D (subscribed to nothing) got:", got(D), [])

        # 2. the sender gets its own message when subscribed
        A.publish("t1", "from-A")
        settle(A, B)
        same("Client A published on t1 while subscribed to t1; A then holds:", got(A, "t1")[-1:], [("t1", b"from-A")])
        same("Client B, subscribed to t1, after A published on t1:", got(B, "t1")[-1:], [("t1", b"from-A")])

        # 3. S twice is the same as once; U stops delivery; S again starts it
        before = len(got(B, "t1"))
        B.subscribe("t1"); B.subscribe("t1")
        B.sync()
        D.publish("t1", "once")
        settle(D, B, A)
        same("B sent S t1 three times in all and then D published \"once\" on t1; B should get it once. B's t1 messages after that:",
             got(B, "t1")[before:], [("t1", b"once")])
        A.send(frame(b"U", "t1"))
        A.sync()
        a_before = len(got(A))
        D.publish("t1", "after-U")
        settle(D, A, B)
        same("A sent U t1; then D published on t1. A should get nothing new, A got:", got(A)[a_before:], [])
        same("B (still subscribed) after D published \"after-U\" on t1:", got(B, "t1")[-1:], [("t1", b"after-U")])
        A.send(frame(b"U", "t1"))      # a second U is harmless
        sub(A, "t1")
        D.publish("t1", "again")
        settle(D, A)
        same("A sent S t1 again after U; D published \"again\" on t1; A got:", got(A)[a_before:], [("t1", b"again")])

        # 4. exact topic match
        E = broker.connect("E")
        sub(E, "a.b", "A.b")
        F = broker.connect("F")
        sub(F, "a", "a.b.c", "a.b")
        D.publish("a.b", "x1"); D.publish("a", "x2"); D.publish("a.b.c", "x3"); D.publish("a.", "x4"); D.publish("A.b", "x5"); D.publish("a.bb", "x6")
        settle(D, E, F)
        same("Topics match exactly. E is subscribed to a.b and A.b, and got:", got(E), [("a.b", b"x1"), ("A.b", b"x5")])
        same("F is subscribed to a, a.b.c and a.b, and got:", got(F), [("a.b", b"x1"), ("a", b"x2"), ("a.b.c", b"x3")])

        # 5. payloads: empty, binary with zeros, the largest, a 64 character topic
        G = broker.connect("G")
        long_topic = "".join(rng.choice(kit.TOPIC_CHARS) for _ in range(64))
        sub(G, "bin", long_topic)
        binary = bytes(range(256)) + b"\0\0\0" + bytes(rng.getrandbits(8) for _ in range(300))
        big = bytes(rng.getrandbits(8) for _ in range(65536))
        sent = [("bin", b""), ("bin", b"\0"), ("bin", binary), (long_topic, big), ("bin", b"after")]
        for t, p in sent:
            D.send_split(publish_frame(t, p), rng, many=rng.random() < 0.3)
        settle(D, G)
        same("G received messages whose payloads are empty, a single 0 byte, all byte values with zeros, 65536 random bytes (on a 64 character topic) and plain text:",
             got(G), sent)

        # 6. a closed client is removed; the others carry on
        H = broker.connect("H")
        sub(H, "t2")
        H.publish("t2", "H-last")
        H.close()
        for i in range(150):
            D.publish("t2", bytes([i % 256]) * 8000)
        settle(D, B, C)
        same("After client H (subscribed to t2) closed its connection, D published 150 messages of 8000 bytes on t2. C should get all of them and in order; C's t2 messages of 8000 bytes:",
             [(t, p[:1]) for t, p in got(C, "t2") if len(p) == 8000], [("t2", bytes([i % 256])) for i in range(150)][:150])
        broker.require_alive("after a subscribed client closed its connection")
        nb = sum(1 for t, p in got(B, "t2") if len(p) == 8000)
        if nb != 150:
            raise Fail("Client B did not get all 150 messages on t2 after another subscriber had closed its connection.", "150", str(nb))

        # 7. several publishers at once, per-publisher order
        subs = [broker.connect(f"s{i}") for i in range(3)]
        for s in subs:
            sub(s, "x")
        pubs = [broker.connect(f"p{i}") for i in range(4)]
        per = 200

        def publisher(i):
            def go():
                for n in range(per):
                    pubs[i].send(publish_frame("x", f"{i}:{n}".encode() + b"." * (n % 50)))
            return go
        import threading
        ts = [threading.Thread(target=publisher(i)) for i in range(4)]
        for t in ts: t.start()
        for t in ts: t.join()
        for s in subs:
            wait_msgs(s, 4 * per, f"Four clients each published {per} messages on x; subscriber {s.name} should receive all {4 * per}", 10)
        time.sleep(0.3)
        for s in subs:
            msgs = [p for t, p in s.messages() if t == "x"]
            if len(msgs) != 4 * per:
                raise Fail(f"Subscriber {s.name} got the wrong number of messages (4 publishers x {per}).", str(4 * per), str(len(msgs)))
            nxt = [0] * 4
            for p in msgs:
                i, n = p.split(b".")[0].split(b":")
                i, n = int(i), int(n)
                if n != nxt[i]:
                    raise Fail(f"Subscriber {s.name} got publisher {i}'s messages out of order (or one twice, or one missing).",
                               f"message {i}:{nxt[i]}", f"message {i}:{n}")
                nxt[i] += 1

        # 8. a publisher that is also a subscriber keeps getting its own messages while publishing a lot
        P = broker.connect("P")
        sub(P, "echo")
        for n in range(300):
            P.send(publish_frame("echo", f"{n}".encode()))
        wait_msgs(P, 300, "A client subscribed to echo published 300 messages on echo and should get all 300 back", 8)
        if [p for t, p in P.messages()] != [f"{n}".encode() for n in range(300)]:
            raise Fail("The echoed messages came back wrong or in the wrong order.", "0, 1, 2 ... 299", kit.clip(str([p for t, p in P.messages()][:12])))
        kit.expect_quiet(P, "After many messages", 0.1)
        took = broker.stop_with_x(D)
    finally:
        broker.kill()
    costs(ctx)
