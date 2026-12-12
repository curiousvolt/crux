"""Stage 9: frames. The broker reads length-prefixed frames split anywhere, rejects bad ones, stops on X."""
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


def valid_stream(rng):
    """A list of valid frames (as bytes) with a description. No routing is assumed: topics are random."""
    frames = []
    for _ in range(rng.randint(30, 60)):
        topic = kit.rand_topic(rng, 1, rng.choice([3, 12, 64]))
        kind = rng.choice("SSUPPPP")
        if kind == "S":
            frames.append(frame(b"S", topic))
        elif kind == "U":
            frames.append(frame(b"U", topic))
        else:
            size = rng.choice([0, 1, 5, 100, 1000, 5000])
            frames.append(publish_frame(topic, bytes(rng.getrandbits(8) for _ in range(size))))
    return frames


def run(ctx):
    rng = ctx.rng
    exe = kit.compile_main(ctx)
    broker = kit.Broker(ctx, exe)
    try:
        port = broker.port
        good = broker.connect("good")

        # 1. valid frames, whole, glued together and split at random places
        a = broker.connect("a")
        stream = b"".join(valid_stream(rng))
        a.send(stream)
        kit.expect_quiet(a, "Many valid frames (S, U and P) sent in one piece")
        for round_ in range(3):
            stream = b"".join(valid_stream(rng))
            a.send_split(stream, rng, many=(round_ == 2))
            kit.expect_quiet(a, f"Valid frames cut into pieces at random byte positions (round {round_ + 1})")
        one = publish_frame("t", b"hello")
        for i in range(len(one)):  # one byte at a time
            a.send(one[i:i + 1])
        kit.expect_quiet(a, "A valid P frame sent one byte at a time")
        biggest = publish_frame("x" * 64, bytes(range(256)) * 256)
        assert len(biggest) == 4 + kit.MAX_BODY
        a.send_split(biggest, rng)
        kit.expect_quiet(a, "A P frame with a 64 character topic and a 65536 byte payload (the largest allowed frame)", 0.6)
        a.send(frame(b"S", "q" * 64) + frame(b"S", "A-z_.9") + frame(b"U", "A-z_.9") + frame(b"P", b"-\0"))
        kit.expect_quiet(a, "S, U and P frames with topics of the allowed characters")

        # 2. valid frames and then a bad one in the same send: E and close
        b = broker.connect("b")
        b.send(frame(b"S", "ok") + publish_frame("ok", b"x") + frame(b"Z", b"abc"))
        kit.expect_error_close(b, "Two valid frames and then a frame of unknown kind Z, all in one send")

        # 3. bad frames, one fresh client for each; the good client must be left alone
        bad = [
            ("a frame with length 0", struct.pack("<I", 0)),
            ("a frame with length 65603 (one more than the largest allowed)", struct.pack("<I", 65603) + b"P" + b"a\0" * 10),
            ("a frame with length 4294967295", struct.pack("<I", 0xFFFFFFFF) + b"P"),
            ("a frame with length 2000000", struct.pack("<I", 2000000) + b"S" + b"abc"),
            ("a frame of kind Z", frame(b"Z", b"abc")),
            ("a frame of kind s (lower case)", frame(b"s", b"abc")),
            ("a frame of kind M (only the broker sends M)", frame(b"M", b"a\0b")),
            ("a frame of kind E (only the broker sends E)", frame(b"E", b"oops")),
            ("a frame whose kind byte is 0", frame(b"\0", b"abc")),
            ("an S frame with an empty topic", frame(b"S", b"")),
            ("an S frame with a 65 character topic", frame(b"S", "a" * 65)),
            ("an S frame with a space in the topic", frame(b"S", b"a b")),
            ("an S frame with a slash in the topic", frame(b"S", b"a/b")),
            ("an S frame with a non-ASCII topic", frame(b"S", "café".encode("utf-8"))),
            ("a U frame with an invalid topic", frame(b"U", b"bad topic!")),
            ("a U frame with an empty topic", frame(b"U", b"")),
            ("a P frame with the invalid topic \"bad topic\"", publish_frame("bad topic", b"payload")),
            ("a P frame with an empty topic", publish_frame("", b"payload")),
            ("a P frame with a 65 character topic", publish_frame("a" * 65, b"payload")),
            ("an X frame with a body (X must be empty)", frame(b"X", b"extra")),
        ]
        for what, data in bad:
            c = broker.connect("bad")
            c.send_split(data, rng, pause=0.002) if rng.random() < 0.5 else c.send(data)
            kit.expect_error_close(c, f"After {what}")
            broker.require_alive(f"after {what}")
        kit.expect_quiet(good, "The well behaved client that stayed connected while others sent bad frames", 0.2)

        # 4. a half sent frame must not block anybody
        slow = broker.connect("slow")
        slow.send(struct.pack("<I", 20)[:2])
        other = broker.connect("other")
        other.send(frame(b"Q", b""))
        kit.expect_error_close(other, "While another client had sent only 2 bytes of a frame header, this client sent a frame of kind Q")
        slow.send(struct.pack("<I", 20)[2:] + b"P" + b"topic\0" + b"0123456789012")
        kit.expect_quiet(slow, "The client that sent a frame in several pieces with long pauses")

        # 5. a client that disappears in the middle of a frame
        gone = broker.connect("gone")
        gone.send(struct.pack("<I", 500) + b"P" + b"abc\0" + b"x" * 100)
        time.sleep(0.05)
        gone.close()
        time.sleep(0.2)
        broker.require_alive("after a client closed its connection in the middle of a frame")
        check = broker.connect("check")
        check.send(frame(b"Q", b""))
        kit.expect_error_close(check, "A new client after another one vanished in the middle of a frame")

        # 6. 64 clients at the same time
        crowd = [broker.connect(f"crowd{i}") for i in range(64)]
        for i, c in enumerate(crowd):
            c.send(frame(b"S", f"topic{i}") + publish_frame(f"topic{i}", b"hi") + frame(b"U", f"topic{i}"))
        time.sleep(0.4)
        for i, c in enumerate(crowd):
            kit.expect_quiet(c, f"Client number {i + 1} of 64 connected at the same time", 0.0)
        crowd[0].send(frame(b"Q", b""))
        kit.expect_error_close(crowd[0], "One of 64 connected clients that sent a frame of kind Q")
        for c in crowd[1:]:
            kit.expect_quiet(c, "A client that was connected with 63 others, after one of them was thrown out", 0.0)
        for c in crowd[1:]:
            c.close()
        time.sleep(0.2)
        broker.require_alive("after 63 clients disconnected together")

        # 7. X stops the broker within 2 seconds, with code 0, closing every connection
        witness = broker.connect("witness")
        kit.expect_quiet(witness, "A client right before X was sent", 0.1)
        stopper = broker.connect("stopper")
        took = broker.stop_with_x(stopper)
        if not witness.wait_closed(2.0):
            raise Fail("The broker stopped after X but did not close the connection of another client.",
                       "all connections closed", "the other client's connection stayed open")
    finally:
        broker.kill()

    # 8. the broker also ends when its standard input ends
    broker = kit.Broker(ctx, exe)
    try:
        c = broker.connect("c")
        c.send(frame(b"S", "x"))
        started = time.monotonic()
        broker.session.process.stdin.close()
        broker.wait_exit(started, 2.0, "after its standard input was closed")
    finally:
        broker.kill()
