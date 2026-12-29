"""Stage 11: backpressure. A client that stops reading never slows the others and is dropped."""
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

SIZE = 8192
COUNT = 3000
WINDOW = 32            # messages the publisher may be ahead of the fast client: about 256 KiB, far below the 1 MiB limit
FILLER = b"x" * (SIZE - 16)


def make(i):
    return struct.pack("<Q", i) + FILLER + struct.pack("<Q", i)


class Counter:
    """Checks every message the fast client gets, in the reader thread."""

    def __init__(self):
        self.count = 0
        self.error = None

    def __call__(self, kind, body):
        if kind != "M":
            if kind == "E" and self.error is None:
                self.error = f"the fast client was sent an E frame: {kit.clip(body.decode('latin-1'))} (it was reading all the time)"
            return
        topic, _, payload = body.partition(b"\0")
        if topic.startswith(b"sync."):
            return
        if payload != make(self.count) and self.error is None:
            got = struct.unpack_from("<Q", payload)[0] if len(payload) >= 8 else None
            self.error = (f"message number {self.count} arrived wrong: expected message {self.count} "
                          f"({SIZE} bytes), got a payload of {len(payload)} bytes holding the number {got}")
        self.count += 1


def load_phase(broker, label, slow_count):
    fast = broker.connect("fast")
    counter = Counter()
    fast.on_frame = counter
    fast.subscribe("load")
    fast.sync()
    counter.count = 0
    slows = []
    for i in range(slow_count):
        s = broker.connect(f"silent{i}", read=False)
        s.send(frame(b"S", "load"))
        slows.append(s)
    time.sleep(0.4)
    pub = broker.connect("publisher", read=False)
    pub.sock.settimeout(4)
    started = time.monotonic()
    last_progress, last_count = started, 0
    for i in range(COUNT):
        while i - counter.count >= WINDOW:
            now = time.monotonic()
            if counter.count != last_count:
                last_count, last_progress = counter.count, now
            if counter.error:
                raise Fail(f"{label}: {counter.error}")
            if now - last_progress > 5:
                raise Fail(f"{label}: the client that reads all the time stopped getting messages. It had {counter.count} of "
                           f"{COUNT} messages ({SIZE} bytes each) and nothing new for 5 seconds, while {slow_count} other "
                           f"subscribed client(s) did not read at all.", f"all {COUNT} messages, at full speed",
                           f"{counter.count} messages, then nothing")
            time.sleep(0.0003)
        if not pub.send(publish_frame("load", make(i))):
            raise Fail(f"{label}: the broker stopped taking messages from the publisher (message {i} of {COUNT}) for 4 seconds, "
                       f"while {slow_count} subscribed client(s) did not read.", "the broker keeps reading", "no progress")
    end = time.monotonic() + 10
    while counter.count < COUNT and time.monotonic() < end and not counter.error:
        time.sleep(0.005)
    if counter.error:
        raise Fail(f"{label}: {counter.error}")
    if counter.count < COUNT:
        raise Fail(f"{label}: the client that reads all the time did not get every message.", f"{COUNT} messages",
                   f"{counter.count} messages")
    took = time.monotonic() - started
    fast.close()
    pub.close()
    return took, slows


def lagging_phase(broker):
    """A client that falls behind by less than 1 MiB for a while must not be dropped: it gets everything later."""
    lag = broker.connect("lagging", read=False)
    counter = Counter()
    lag.on_frame = counter
    lag.send(frame(b"S", "load"))
    time.sleep(0.4)
    pub = broker.connect("publisher2", read=False)
    pub.sock.settimeout(4)
    n = 90
    for i in range(n):
        if not pub.send(publish_frame("load", make(i))):
            raise Fail(f"While one client was not reading (and less than 1 MiB was waiting for it), the broker stopped taking messages from the publisher after {i} messages of {SIZE} bytes.",
                       "the publisher can keep sending", "the broker did not read from the publisher for 4 seconds")
    time.sleep(0.6)
    lag.start_reader()
    end = time.monotonic() + 8
    while counter.count < n and time.monotonic() < end and not counter.error and not lag.closed.is_set():
        time.sleep(0.01)
    if counter.error:
        raise Fail(f"Client that read late: {counter.error}")
    if counter.count < n:
        raise Fail(f"A client that did not read for a moment while {n} messages of {SIZE} bytes ({n * SIZE // 1024} KiB, less than 1 MiB) "
                   "were sent to it was dropped or lost messages. Only a client with more than 1 MiB waiting may be dropped.",
                   f"all {n} messages", f"{counter.count} messages; " + (lag.close_reason or "connection still open"))
    lag.close()
    pub.close()


def drained_and_closed(conn, limit=15.0):
    """Read what the broker still sends to a client that never read. Returns (closed, bytes, saw_E_slow)."""
    sock = conn.sock
    sock.settimeout(1.0)
    end = time.monotonic() + limit
    total, tail = 0, b""
    while time.monotonic() < end:
        try:
            data = sock.recv(1 << 20)
        except TimeoutError:
            continue
        except OSError:
            return True, total, b"slow" in tail
        if not data:
            return True, total, b"slow" in tail
        total += len(data)
        tail = (tail + data)[-200:]
        if total > 200 * 1024 * 1024:
            break
    return False, total, False


# Decision: who is cut off, and when. The broker has 16 MB for messages that wait, and 60 clients.
MB = 1 << 20
MEMORY_LIMIT = 16 * MB
PAUSE_LIMIT = 4 * MB    # 2 seconds of a feed of 2 MB a second, while a laptop changes its Wi-Fi access point
CUT_LIMIT = 4           # of 40 clients that were behind for a moment


def fell_behind(broker, clients, sent):
    """Release the clients and return those that were cut off. All others must get every message."""
    time.sleep(0.3)
    cut = [c for c in clients if "E" in c.kinds() or c.closed.is_set()]
    broker.phase("read")
    for c in clients:
        if c in cut:
            continue
        want = sent[c.name]
        c.wait_for(lambda frames: sum(k == "M" and not b.startswith(b"sync.") for k, b in frames) >= want, 10)
        numbers = [struct.unpack_from("<Q", payload)[0] for _, payload in c.messages()]
        if numbers != list(range(want)):
            raise Fail(f"{c.name} paused and was not cut off, so it must get every message, in order.", f"{want} messages",
                       f"{len(numbers)} messages" + (", then " + c.close_reason if c.close_reason else ""))
    return cut


def one_pauses(ctx, exe):
    """One client stops reading for good. Returns the bytes it could be behind before it was cut off, and the most
    heap bytes the broker held."""
    broker = kit.CountedBroker(ctx, exe, "one")
    try:
        silent = broker.subscriber("silent", "feed")
        publisher = broker.connect("publisher")
        broker.phase("wait", held=[silent])
        step = 16
        survived = 0
        for i in range(0, 20 * MB // SIZE, step):
            for k in range(i, i + step):
                publisher.publish("feed", make(k))
            publisher.sync()
            broker.control.sync()
            silent.wait_for(lambda frames: any(kind == "E" for kind, _ in frames), 0.02)
            if "E" in silent.kinds() or silent.closed.is_set():
                break
            survived = (i + step) * SIZE
        held = broker.finish()["wait"]["held"]
    finally:
        broker.kill()
    return survived, held


def all_pause(ctx, exe):
    """60 clients stop reading at once, each on a topic of its own. Returns the most heap bytes the broker held."""
    broker = kit.CountedBroker(ctx, exe, "all")
    try:
        clients = [broker.subscriber(f"client{i}", f"feed.{i}") for i in range(60)]
        publisher = broker.connect("publisher")
        broker.phase("wait", held=clients)
        for i in range(64):  # half a MB for each
            for k in range(60):
                publisher.publish(f"feed.{k}", make(i))
        publisher.sync()
        return broker.finish()["wait"]["held"]
    finally:
        broker.kill()


def short_pause(ctx, exe):
    """One client is 4 MB behind. Then 40 others pause for a moment. Returns how many of the 41 were cut off."""
    broker = kit.CountedBroker(ctx, exe, "short")
    try:
        far = broker.subscriber("far", "feed")
        clients = [broker.subscriber(f"client{i}", f"feed.{i}") for i in range(40)]
        publisher = broker.connect("publisher")
        broker.phase("wait", held=[far] + clients)
        sent = {"far": 480} | {c.name: 30 for c in clients}
        for i in range(480):
            publisher.publish("feed", make(i))
        for i in range(30):
            for k in range(40):
                publisher.publish(f"feed.{k}", make(i))
        publisher.sync()
        return len(fell_behind(broker, [far] + clients, sent))
    finally:
        broker.kill()


def costs(ctx):
    exe = kit.compile_counted(ctx)
    survived, held_one = one_pauses(ctx, exe)
    held_all = all_pause(ctx, exe)
    cut = short_pause(ctx, exe)
    ctx.measure("pause that one client survives", survived, "bytes", at_least=PAUSE_LIMIT,
                think="Only one client is behind. What stops it from using the memory that nobody else needs?")
    ctx.measure("held for one silent client", held_one, "bytes", None, MEMORY_LIMIT,
                think="How many bytes does your broker really hold for each byte that waits?")
    ctx.measure("held while 60 clients pause", held_all, "bytes", None, MEMORY_LIMIT,
                think="Multiply what one client may hold by the number of clients that can stop at the same time.")
    ctx.measure("clients cut off when 40 pause for a moment", cut, "clients", 0, CUT_LIMIT,
                think="When the memory is used up, who is cut off, and is that the client that uses most of it?")


def run(ctx):
    exe = kit.compile_main(ctx)
    broker = kit.Broker(ctx, exe)
    try:
        base_time, _ = load_phase(broker, "Without any silent client", 0)
        lagging_phase(broker)
        loaded_time, slows = load_phase(broker, "With 2 silent clients subscribed to the same topic", 2)
        kit.clip("")
        print(f"INFO baseline {base_time:.2f}s, with 2 silent clients {loaded_time:.2f}s", file=sys.stderr)
        if loaded_time > max(4 * base_time, base_time + 3.0):
            raise Fail("The client that reads all the time got its messages much more slowly while two other clients did not read.",
                       f"about the same time as without them ({base_time:.2f} s), at most {max(4 * base_time, base_time + 3.0):.2f} s",
                       f"{loaded_time:.2f} s for {COUNT} messages of {SIZE} bytes")
        broker.require_alive("while clients did not read")
        for n, s in enumerate(slows):
            closed, total, saw = drained_and_closed(s)
            if not closed:
                raise Fail(f"Silent client {n + 1} subscribed to a topic that got {COUNT * SIZE // (1 << 20)} MB of messages and did not read any of it. "
                           "The broker must drop a client whose outbox holds more than 1 MiB.", "the connection closed by the broker (after at most about 1 MiB plus what the network buffers held)",
                           f"still open after reading {total >> 20} MB from it")
        fresh = broker.connect("fresh")
        fresh.subscribe("again")
        fresh.sync()
        fresh.publish("again", b"hello")
        fresh.wait_for(lambda fr: any(k == "M" and b.endswith(b"hello") for k, b in fr), 3)
        if not any(b.endswith(b"hello") for k, b in fresh.frames if k == "M"):
            raise Fail("After the silent clients were dropped a new client could not receive a message any more.", "the message", "nothing")
        broker.stop_with_x(fresh)
    finally:
        broker.kill()
    costs(ctx)
