"""Stage 12: measure. `bus.exe bench` prints five numbers; the broker passes a final round trip."""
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

import re
import threading

frame, publish_frame = kit.frame, kit.publish_frame

NAMES = ["spsc_msgs_per_sec", "mpsc_msgs_per_sec", "pingpong_p50_ns", "pingpong_p99_ns", "pingpong_max_ns"]


def run(ctx):
    exe = kit.compile_main(ctx)

    # ---- bench
    session = kit.start_bus(ctx, exe, "bench", shown="bus.exe bench")
    lines = []
    end = time.monotonic() + 25
    while time.monotonic() < end:
        try:
            line = session.receive(max(0.1, end - time.monotonic()))
        except Fail:
            break
        if line is None:
            break
        lines.append(line.strip())
    try:
        code = session.process.wait(max(0.1, end - time.monotonic()))
    except Exception:
        session.kill()
        raise Fail("`bus.exe bench` did not finish within 25 seconds.", "five lines of numbers within a few seconds",
                   "\n".join(lines[-6:]) or session.errors())
    if code != 0:
        raise Fail(f"`bus.exe bench` stopped with exit code {code}.", "exit code 0", session.errors())
    values = {}
    for line in lines:
        m = re.fullmatch(r"([a-z0-9_]+) (\d+)", line)
        if m and m.group(1) in NAMES:
            if m.group(1) in values:
                raise Fail(f"`bus.exe bench` printed {m.group(1)} twice.", "each of the five lines once", "\n".join(lines))
            values[m.group(1)] = int(m.group(2))
    missing = [n for n in NAMES if n not in values]
    if missing:
        raise Fail("`bus.exe bench` did not print every line in the form `name N` (a name, one space, whole number of nanoseconds or messages, nothing else on the line).",
                   "lines: " + ", ".join(f"{n} N" for n in NAMES), "\n".join(lines) or "(no output)")
    v = values
    print("INFO bench", values, file=sys.stderr)
    if not (v["pingpong_p50_ns"] <= v["pingpong_p99_ns"] <= v["pingpong_max_ns"]):
        raise Fail("The ping-pong numbers are out of order.", "pingpong_p50_ns <= pingpong_p99_ns <= pingpong_max_ns",
                   f"p50 {v['pingpong_p50_ns']}, p99 {v['pingpong_p99_ns']}, max {v['pingpong_max_ns']}")
    if not (20 <= v["pingpong_p50_ns"] <= 100000):
        raise Fail("pingpong_p50_ns is not believable for a ping-pong between two threads.",
                   "between 20 and 100000 nanoseconds (a message crossing from one core to another and back takes about 100 to 500 ns)",
                   str(v["pingpong_p50_ns"]))
    for name in ("spsc_msgs_per_sec", "mpsc_msgs_per_sec"):
        if v[name] <= 1000000:
            raise Fail(f"{name} is too small.", "more than 1 million messages per second", str(v[name]))

    # ---- broker round trip: 8 clients, 2000 messages, all delivered, in order
    broker = kit.Broker(ctx, exe)
    try:
        clients = [broker.connect(f"c{i}") for i in range(8)]
        for c in clients:
            c.subscribe("bench")
            c.sync()
        per = 250

        def sender(i):
            for n in range(per):
                clients[i].send(publish_frame("bench", f"{i}:{n}".encode() + b"." * (n % 40)))
        ts = [threading.Thread(target=sender, args=(i,)) for i in range(8)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        for c in clients:
            ok = c.wait_for(lambda fr: sum(1 for k, b in fr if k == "M" and not b.startswith(b"sync.")) >= 8 * per, 10)
            msgs = [p for t, p in c.messages()]
            if not ok or len(msgs) != 8 * per:
                raise Fail(f"Round trip: 8 clients each published {per} messages on one topic and all subscribed to it. {c.name} should get all {8 * per}.",
                           str(8 * per), f"{len(msgs)} messages within 10 seconds")
        time.sleep(0.2)
        for c in clients:
            msgs = [p for t, p in c.messages()]
            nxt = [0] * 8
            if len(msgs) != 8 * per:
                raise Fail(f"{c.name} got extra messages in the round trip.", str(8 * per), str(len(msgs)))
            for p in msgs:
                i, n = p.split(b".")[0].split(b":")
                i, n = int(i), int(n)
                if n != nxt[i]:
                    raise Fail(f"Round trip: {c.name} got client {i}'s messages out of order, twice or with one missing.",
                               f"message {i}:{nxt[i]}", f"message {i}:{n}")
                nxt[i] += 1
        broker.stop_with_x(clients[0])
    finally:
        broker.kill()

    # ---- against a real broker: nats-server, the same client, the same messages
    compare_with_nats(ctx, exe)


def compare_with_nats(ctx, exe):
    """One client publishes 64-byte messages on a topic it is subscribed to and waits for each to come back.
    The same Python client code talks to your broker and to nats-server; 3 rounds each, alternating who
    goes first, and the median of the 3 ratios of median round trips is judged."""
    nats = kit.NatsServer(ctx)
    broker = kit.Broker(ctx, exe)
    try:
        theirs_c = kit._NatsClient(nats.port, "rt")
        yours_c = kit._BusClient(broker.port, "rt")
        warm_t = kit.round_trips(theirs_c, 200)  # warm-up, not counted
        warm_y = kit.round_trips(yours_c, 200)
        ratios, rows = [], []
        if warm_y[0] > 10 * warm_t[0]:
            # Far too slow to be worth 6000 more trips: judge on the warm-up alone.
            ratios, rows = [warm_y[0] / warm_t[0]] * 3, [(warm_y, warm_t)] * 3
        for run in range(3 if not rows else 0):
            if run % 2 == 0:
                t = kit.round_trips(theirs_c, 2000)
                y = kit.round_trips(yours_c, 2000)
            else:
                y = kit.round_trips(yours_c, 2000)
                t = kit.round_trips(theirs_c, 2000)
            rows.append((y, t))
            ratios.append(y[0] / t[0])
        theirs_c.close()
        yours_c.close()
    finally:
        broker.kill()
        nats.stop()
    order = sorted(range(3), key=lambda i: ratios[i])
    mid = order[1]
    (y50, y99), (t50, t99) = rows[mid]
    print(f"INFO broker round trip, 64-byte messages, one client: yours p50 {y50:.0f} us, p99 {y99:.0f} us; "
          f"nats-server v2.15.3 p50 {t50:.0f} us, p99 {t99:.0f} us; ratio of medians {ratios[mid]:.2f}", file=sys.stderr)
    if ratios[mid] > 2.0:
        raise Fail("Broker round trip compared with nats-server: one client publishes a 64-byte message on a topic it is "
                   "subscribed to and waits for it to come back, 2000 times. The same client code talks to both "
                   "brokers (median of 3 rounds).",
                   f"a median round trip at most 2 times nats-server's ({t50:.0f} microseconds)",
                   f"{y50:.0f} microseconds, {ratios[mid]:.2f} times nats-server's. A gap of tens of milliseconds "
                   "usually means the broker sleeps or polls instead of letting select() wait for the sockets, or that it "
                   "sends one frame in two writes while Nagle's algorithm is on (set TCP_NODELAY on each accepted socket).")
