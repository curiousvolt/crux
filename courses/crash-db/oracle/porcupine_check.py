"""Checks the course's linearizability checker (tests/kit.py, lin_key) against Porcupine's published answers.

Porcupine (github.com/anishathalye/porcupine, MIT) is the linearizability checker used in etcd's test suite.
Its repository ships histories with known answers: 103 Jepsen histories of a real etcd cluster (read, write
and compare-and-set on one register) and 6 key-value histories (get, put, append on many keys). This script
downloads them at a pinned commit, runs our checker on each, and fails if any answer differs.

Run by `crux validate crash-db` (course.json "self_checks"). Usage: python porcupine_check.py
"""
import hashlib
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tests"))
sys.path.insert(0, str(HERE.parents[2] / "cli"))
import kit  # noqa: E402

# The same search budget the stage tests give lin_key (its default): an answer the tests could not reach
# in that budget counts as undecided here too, never as agreement.
BUDGET = 400_000
COMMIT = "97cd067defd99df172053ba7f4ca5bbae57fe446"
BASE = f"https://raw.githubusercontent.com/anishathalye/porcupine/{COMMIT}/"
PINNED = json.loads((HERE / "porcupine_pinned.json").read_text(encoding="utf-8"))  # file -> sha256


def fetch(name):
    folder = Path(os.environ.get("CRUX_VENDOR") or Path.home() / ".crux" / "vendor") / "porcupine"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name.replace("/", "_")
    want = PINNED[name]
    if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == want:
        return path.read_text(encoding="utf-8")
    with urllib.request.urlopen(BASE + name, timeout=60) as r:
        data = r.read()
    got = hashlib.sha256(data).hexdigest()
    if got != want:
        raise SystemExit(f"{name}: SHA-256 {got}, expected {want}")
    path.write_bytes(data)
    return data.decode("utf-8")


# ---------------------------------------------------------------- expected answers, read from Porcupine's own test file

def expected_etcd():
    text = fetch("porcupine_test.go")
    return {int(n): v == "true" for n, v in re.findall(r"checkJepsen\(t, (\d+), (true|false)\)", text)}


# ---------------------------------------------------------------- etcd: one register, read / write / cas

def apply_register(state, kind, arg):
    if kind == "read":
        return state, state
    if kind == "write":
        return arg, None
    frm, to = arg  # cas
    return (to, True) if state == frm else (state, False)


def parse_etcd(text):
    """Same rules as Porcupine's parseJepsenLog. Operations still open at the end, and timed-out reads,
    have no answer."""
    ops, open_ops, step = [], {}, 0
    pat = re.compile(r"^INFO\s+jepsen\.util\s+-\s+(\d+)\s+:(invoke|ok|fail)\s+:(read|write|cas)\s+(.*)$")
    for line in text.splitlines():
        m = pat.match(line.strip())
        if not m:
            continue
        proc, typ, f, val = int(m.group(1)), m.group(2), m.group(3), m.group(4).strip()
        step += 1
        if typ == "invoke":
            if f == "read":
                arg = None
            elif f == "write":
                arg = int(val)
            else:
                a, b = re.findall(r"\d+", val)
                arg = (int(a), int(b))
            op = {"client": proc, "seq": step, "kind": f, "arg": arg, "inv": step, "resp": None, "result": None}
            open_ops[proc] = op
            ops.append(op)
            continue
        op = open_ops.pop(proc)
        if f == "read" and val == ":timed-out":
            continue  # unknown: no answer
        op["resp"] = step
        if f == "read":
            op["result"] = None if val == "nil" else int(val)
        elif f == "cas":
            op["result"] = typ == "ok"
        else:
            op["result"] = None
    return ops


# ---------------------------------------------------------------- kv: many keys, get / put / append

def apply_kv_append(state, kind, arg):
    if kind == "get":
        return state, state
    if kind == "put":
        return arg, None
    return state + arg, None  # append


def parse_kv(text):
    """Porcupine's kv histories: one line per event. Keys are independent, so each key is checked alone."""
    by_key, open_ops, step = {}, {}, 0
    pat = re.compile(r':process (\d+), :type :(invoke|ok), :f :(get|put|append), :key "([^"]*)", :value (nil|"[^"]*")')
    for line in text.splitlines():
        m = pat.search(line)
        if not m:
            continue
        step += 1
        proc, typ, f, key, val = int(m.group(1)), m.group(2), m.group(3), m.group(4), m.group(5)
        val = None if val == "nil" else val[1:-1]
        if typ == "invoke":
            op = {"client": proc, "seq": step, "kind": f, "arg": val if f != "get" else None, "inv": step,
                  "resp": None, "result": None}
            open_ops[proc] = op
            by_key.setdefault(key, []).append(op)
        else:
            op = open_ops.pop(proc)
            op["resp"] = step
            op["result"] = val if f == "get" else None
    return by_key


def main():
    problems, undecided, checked = [], [], 0
    etcd = expected_etcd()
    for n, want in sorted(etcd.items()):
        name = f"test_data/jepsen/etcd_{n:03d}.log"
        t0 = time.time()
        got = kit.lin_key(parse_etcd(fetch(name)), budget=BUDGET, apply=apply_register, initial=None)
        checked += 1
        print(f"{name}: ours {got}, Porcupine {want} ({time.time() - t0:.1f} s)", flush=True)
        if got is None:
            undecided.append(name)
        elif got != want:
            problems.append(f"{name}: ours {got}, Porcupine {want}")
    for size in ("c01", "c10", "c50"):
        for verdict in ("ok", "bad"):
            name = f"test_data/kv/{size}-{verdict}.txt"
            results = [kit.lin_key(ops, budget=BUDGET, apply=apply_kv_append, initial="")
                       for ops in parse_kv(fetch(name)).values()]
            got = None if None in results and False not in results else all(r is True for r in results)
            checked += 1
            if got is None:
                problems.append(f"{name}: search cut off")
            elif got != (verdict == "ok"):
                problems.append(f"{name}: ours {got}, Porcupine {verdict == 'ok'}")
    for p in problems:
        print("BAD ", p)
    agree = checked - len(problems) - len(undecided)
    print(f"{checked} Porcupine histories: {agree} same answer, {len(problems)} different answer, "
          f"{len(undecided)} undecided within the tests' search budget of {BUDGET:,} states.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
