"""Stage 1: memory. SET, GET, DEL and ERR, with data kept only in memory."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import kit  # noqa: E402
from crux_test import Fail  # noqa: E402


def run(ctx):
    rng = ctx.rng
    folder = ctx.tmp / "made-by-your-program" / "db"
    db = kit.Db(ctx, folder)
    if not folder.is_dir():
        raise Fail("`serve DIR` must create DIR when it does not exist.", f"folder {folder.name} exists", "no such folder")

    # exact small cases
    db.expect("GET a", "NONE")
    db.expect("SET a 1", "OK")
    db.expect("GET a", "VALUE 1")
    db.expect("SET a 2", "OK")
    db.expect("GET a", "VALUE 2")
    db.expect("DEL a", "OK")
    db.expect("GET a", "NONE")
    db.expect("DEL a", "OK")  # a missing key is not an error
    db.expect("DEL never-there", "OK")
    db.expect("SET greeting hello brave new world", "OK")
    db.expect("GET greeting", "VALUE hello brave new world")
    db.expect("SET sp x  y   z", "OK")
    db.expect("GET sp", "VALUE x  y   z")  # spaces inside a value are kept
    db.expect("SET cmd SET b 5", "OK")
    db.expect("GET cmd", "VALUE SET b 5")
    db.expect("GET b", "NONE")
    db.expect("SET word NONE", "OK")
    db.expect("GET word", "VALUE NONE")
    db.expect("SET k.1-2_3 v", "OK")
    db.expect("GET k.1-2_3", "VALUE v")
    db.expect("SET -dash x", "OK")
    db.expect("GET -dash", "VALUE x")
    db.expect("SET A a", "OK")
    db.expect("SET a b", "OK")
    db.expect("GET A", "VALUE a")  # keys are case sensitive
    db.expect("GET a", "VALUE b")
    odd = "!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~"
    db.expect(f"SET odd {odd}", "OK")
    db.expect("GET odd", f"VALUE {odd}")
    long_key = "k" * 100
    long_value = kit.rand_value(rng, 1000, 1000)
    db.expect(f"SET {long_key} {long_value}", "OK")
    db.expect(f"GET {long_key}", f"VALUE {long_value}")

    # things that must be refused: the answer starts with ERR, nothing changes, the program keeps running
    bad = ["SET", "SET onlykey", "GET", "DEL", "FOO", "FOO bar baz", "GET a b", "DEL a b", "SET bad/key 1",
           "SET bad:key 1", "GET bad/key", "HELLO", "SET " + "k" * 101 + " v", "GET " + "k" * 101,
           "", "SET a  b", "SET a b ", "SET v " + "x" * 1001]  # an empty line, a value with a leading or trailing space, a value of 1001 characters
    for line in bad:
        db.expect_err(line)
    db.expect("GET a", "VALUE b")  # nothing changed
    db.expect("GET onlykey", "NONE")
    db.expect("SET after-errors fine", "OK")
    db.expect("GET after-errors", "VALUE fine")

    # random operations against a plain dict
    model = {}
    keys = ["r." + kit.rand_key(rng, rng.randint(1, 4)) for _ in range(8)] + ["r.x", "r.y", "r.z"]
    for step in range(260):
        roll = rng.random()
        key = rng.choice(keys)
        if roll < 0.35:
            value = kit.rand_value(rng, 1, 60)
            db.expect(f"SET {key} {value}", "OK")
            model[key] = value
        elif roll < 0.45:
            db.expect(f"DEL {key}", "OK")
            model.pop(key, None)
        elif roll < 0.55:
            db.expect_err(rng.choice(["SET", f"SET {key}", "GET", "NOPE", f"GET {key} extra", "DEL"]))
        else:
            db.expect(f"GET {key}", f"VALUE {model[key]}" if key in model else "NONE")
    for key in keys:
        db.expect(f"GET {key}", f"VALUE {model[key]}" if key in model else "NONE")

    # the end of input ends the program with exit code 0
    code = db.finish()
    if code != 0:
        raise Fail("When its input ends, the program must stop with exit code 0.", "exit code 0", f"exit code {code}")
    # an existing, empty folder is fine, and a fresh start knows nothing in this stage? (it may or may not
    # keep data yet, so only check that it starts)
    db2 = kit.Db(ctx, ctx.tmp / "second")
    db2.expect("SET q 1", "OK")
    db2.expect("GET q", "VALUE 1")
    if db2.finish() != 0:
        raise Fail("When its input ends, the program must stop with exit code 0.", "exit code 0", "another exit code")
