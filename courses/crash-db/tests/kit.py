"""Shared by the stage tests of this course.

Part A: crashes and power cuts (fault_env, power_cut).
Part B: helpers for the one-machine stages 1 to 6 (Db, models, crash cases).
Part C: helpers for the cluster stages 7 to 14 (Node, Probe, FollowerModel, Sim, linearizability check).

Everything here works from the contract only. Randomness always comes from ctx.rng.
"""
import json
import os
import shutil
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from crux_test import Fail

FAULTS = Path(__file__).resolve().parent / "faults"
# Seconds a program may take to start and print its first line (READY, or ready for a node). Starting Python
# and importing the program is slow on a busy machine, many tests run side by side, and Windows starts processes
# slowly. Answers to later lines keep their own, shorter limit (10 s). A slow start is not a wrong answer.
STARTUP_TIMEOUT = 60

KEY_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_.-"
PRINTABLE = "".join(chr(c) for c in range(32, 127))


# ======================================================================== A: crashes and power cuts

def fault_env(sync_log, crash_at=0, when="before", seed=None):
    """Environment for ctx.start. sync_log: file outside the program's DIR that records every fsync.
    crash_at: stop the program at that disk step, `when` is "before" or "after" the step (exit code 86)."""
    env = {"PYTHONPATH": str(FAULTS), "PYTHONDONTWRITEBYTECODE": "1", "CRUX_SYNC_LOG": str(sync_log)}
    if crash_at:
        env |= {"CRUX_CRASH_AT": str(crash_at), "CRUX_CRASH_WHEN": when}
    if seed is not None:
        env["CRUX_SEED"] = str(seed)
    return env


def power_cut(folder, sync_log):
    """After the program is killed: cut each file in folder to the size that was last synced."""
    synced = {}
    if Path(sync_log).exists():
        for line in Path(sync_log).read_text("ascii").splitlines():
            if line.startswith("sync "):
                _, file_id, size = line.split()
                synced[int(file_id)] = int(size)
    if not Path(folder).exists():
        return
    for path in Path(folder).rglob("*"):
        if path.is_file():
            info = path.stat()
            safe = synced.get(info.st_ino, 0)
            if safe < info.st_size:
                os.truncate(path, safe)


def disk_steps(sync_log):
    """How many disk steps the program has taken so far (lines in its sync log)."""
    try:
        return len(Path(sync_log).read_text("ascii").splitlines())
    except FileNotFoundError:
        return 0


def parallel(tasks, workers=8):
    """Run callables in threads. Returns their results in order. If some raise Fail, the first one
    (by position) is raised after the others have stopped; tasks not yet started are skipped."""
    stop = threading.Event()

    def wrap(task):
        def inner():
            if stop.is_set():
                return None
            try:
                return task()
            except Fail:
                stop.set()
                raise
        return inner

    with ThreadPoolExecutor(workers) as pool:
        futures = [pool.submit(wrap(t)) for t in tasks]
        results, first = [], None
        for future in futures:
            try:
                results.append(future.result())
            except Fail as fail:
                results.append(None)
                first = first or fail
        if first:
            raise first
        return results


def tail(lines, n=10):
    lines = list(lines)
    cut = lines[-n:]
    return ("... " if len(lines) > n else "") + " | ".join(cut) if cut else "(nothing)"


def clip(text, n=160):
    text = str(text)
    return text if len(text) <= n else text[:n - 3] + "..."


# ======================================================================== B: one machine (stages 1 to 6)

def rand_key(rng, n=None):
    n = n or rng.randint(1, 12)
    return "".join(rng.choice(KEY_CHARS) for _ in range(n))


def rand_value(rng, lo=1, hi=40):
    n = rng.randint(lo, hi)
    chars = [rng.choice(PRINTABLE) for _ in range(n)]
    chars[0] = rng.choice(PRINTABLE[1:])
    chars[-1] = rng.choice(PRINTABLE[1:])
    return "".join(chars)


class Db:
    """A running `serve DIR`. hist: list of "command -> answer" for messages."""

    def __init__(self, ctx, folder, env=None, hist=None, wait=True):
        self.ctx = ctx
        self.folder = Path(folder)
        self.hist = hist if hist is not None else []
        self.session = ctx.start("serve", folder, env=env)
        self.ready = False
        if wait:
            first = self.session.receive(STARTUP_TIMEOUT)
            if first is None:
                raise Fail("Your program ended before it printed READY.", "READY", self.session.errors())
            if first.strip() != "READY":
                raise Fail("The first line your program printed was not READY.", "READY", clip(first))
            self.ready = True

    def say(self, line):
        """Send a line without waiting. False if the program has ended."""
        return self.session.send(line)

    def hear(self, timeout=10):
        """The next answer, or None if the program ended."""
        answer = self.session.receive(timeout)
        return None if answer is None else answer.rstrip()

    def ask(self, line, timeout=10):
        self.hist.append(line)
        if not self.session.send(line):
            raise Fail(f"Your program had already ended when I sent `{clip(line, 80)}`.", "an answer",
                       self.session.errors())
        answer = self.session.receive(timeout)
        if answer is None:
            raise Fail(f"Your program ended when I sent `{clip(line, 80)}`.", "an answer", self.session.errors())
        self.hist[-1] = f"{clip(line, 60)} -> {clip(answer, 40)}"
        return answer.rstrip()

    def expect(self, line, want):
        got = self.ask(line)
        if got != want:
            raise Fail(f"I sent `{clip(line, 100)}`. Recent commands: {tail(self.hist)}", want, got)
        return got

    def expect_err(self, line):
        got = self.ask(line)
        if not got.startswith("ERR"):
            raise Fail(f"I sent `{clip(line, 100)}`, which is not a valid command, so the answer should start "
                       f"with ERR. Recent commands: {tail(self.hist)}", "ERR ...", got)

    def get(self, key):
        answer = self.ask(f"GET {key}")
        if answer == "NONE":
            return None
        if answer.startswith("VALUE "):
            return answer[6:]
        raise Fail(f"I sent `GET {key}`; the answer must be `VALUE v` or `NONE`. Recent commands: {tail(self.hist)}",
                   "VALUE ... or NONE", clip(answer))

    def state(self, keys):
        """{key: value} for the keys that exist."""
        found = {}
        for key in keys:
            value = self.get(key)
            if value is not None:
                found[key] = value
        return found

    def kill(self):
        self.session.kill()

    def finish(self):
        return self.session.finish()


def script_keys(script):
    keys = []
    for line in script:
        parts = line.split(" ")
        if parts[0] in ("SET", "GET", "DEL") and len(parts) > 1 and parts[1] not in keys:
            keys.append(parts[1])
    return keys


def durable_states(script):
    """The data that is safely stored after the first i commands of script, for i = 0..len(script).
    Only SET and DEL outside a transaction, and COMMIT, change it."""
    states = [{}]
    current, txn = {}, None
    for line in script:
        parts = line.split(" ", 2)
        cmd = parts[0]
        if cmd == "BEGIN" and txn is None:
            txn = []
        elif cmd == "ROLLBACK" and txn is not None:
            txn = None
        elif cmd == "COMMIT" and txn is not None:
            for op in txn:
                apply_op(current, op)
            txn = None
        elif cmd in ("SET", "DEL") and len(parts) >= 2:
            op = (cmd, parts[1], parts[2] if len(parts) > 2 else None)
            if txn is not None:
                txn.append(op)
            else:
                apply_op(current, op)
        states.append(dict(current))
    return states


def apply_op(data, op):
    if op[0] == "SET":
        data[op[1]] = op[2]
    else:
        data.pop(op[1], None)


def state_diff(got, want):
    """A sentence about the first difference between two {key: value} dicts, or None."""
    for key in sorted(set(got) | set(want)):
        if got.get(key) != want.get(key):
            return (f"GET {key} gave {'NONE' if key not in got else 'VALUE ' + clip(got[key], 50)}, "
                    f"expected {'NONE' if key not in want else 'VALUE ' + clip(want[key], 50)}")
    return None


def describe_script(script, upto=None, limit=14):
    shown = script if upto is None else script[:upto]
    text = "; ".join(clip(c, 28) for c in shown[-limit:])
    return ("... " if len(shown) > limit else "") + text


def wal_size(folder):
    try:
        return (Path(folder) / "wal.log").stat().st_size
    except FileNotFoundError:
        return 0


def folder_bytes(folder):
    total = 0
    for path in Path(folder).rglob("*"):
        if path.is_file():
            total += path.stat().st_size
    return total


def run_script(ctx, folder, script, sync_log=None, crash_at=0, when="before", timeout=10):
    """Start serve on folder, send the commands one at a time and wait for each answer, until the program
    dies or the commands end. Returns (answers, died). The program is killed at the end."""
    env = fault_env(sync_log, crash_at, when) if sync_log else None
    answers = []
    db = Db(ctx, folder, env=env, wait=False)
    try:
        first = db.session.receive(STARTUP_TIMEOUT)
        if first is None:
            return answers, True
        if first.strip() != "READY":
            raise Fail("The first line your program printed was not READY.", "READY", clip(first))
        for line in script:
            db.hist.append(line)
            if not db.say(line):
                return answers, True
            answer = db.hear(timeout)
            if answer is None:
                return answers, True
            db.hist[-1] = f"{clip(line, 60)} -> {clip(answer, 40)}"
            answers.append(answer)
        return answers, False
    finally:
        db.kill()


def crash_case(ctx, name, script, crash_at, when, power, extra_script=None, keys=None, compact_after=False):
    """One crash experiment. The script runs with the program stopped at disk step crash_at (before or after
    it); then optionally the power is cut; then the program is restarted without faults.
    Checks that every answered change is there, that at most the one unanswered command took effect,
    that writing after recovery works and survives another restart. Returns the number of answers seen."""
    base = ctx.tmp / name
    folder = base / "db"
    sync_log = base / "sync.log"
    base.mkdir(parents=True, exist_ok=True)
    answers, died = run_script(ctx, folder, script, sync_log, crash_at, when)
    if power:
        power_cut(folder, sync_log)
    a = len(answers)
    states = durable_states(script)
    allowed = [states[a]] + ([states[a + 1]] if a < len(script) else [])
    keys = keys or script_keys(script)
    where = (f"stopped {when} disk step {crash_at}" if died else "stopped after the last command")
    cut = " and the power was cut (everything not synced was removed)" if power else ""
    context = (f"I ran: {describe_script(script, a + (1 if a < len(script) else 0))}. Your program was {where}"
               f"{cut}; it had answered {a} of {len(script)} commands "
               f"({'the last answer was `' + answers[-1] + '`' if answers else 'no answers yet'}). ")
    db = Db(ctx, folder, hist=[])
    try:
        got = db.state(keys)
        diffs = [state_diff(got, want) for want in allowed]
        if all(diffs):
            raise Fail(context + "After restarting, the data was wrong: " + diffs[0]
                       + (f" (or, if the unanswered command had also happened: {diffs[1]})" if len(diffs) > 1 else "")
                       + ". Everything answered `OK` must still be there, and nothing else except possibly the "
                         "one unanswered command.")
        matched = allowed[0] if not diffs[0] else allowed[1]
        extra_key = "zz.after.crash"
        extra_value = "written after recovery " + str(crash_at)
        db.expect(f"SET {extra_key} {extra_value}", "OK")
        if compact_after:
            db.expect("COMPACT", "OK")
            got = db.state(keys)
            if state_diff(got, matched):
                raise Fail(context + "COMPACT after recovery changed the data: " + state_diff(got, matched))
    finally:
        db.kill()
    db = Db(ctx, folder, hist=[])
    try:
        got = db.state(keys + [extra_key])
        want = dict(matched)
        want[extra_key] = extra_value
        if state_diff(got, want):
            raise Fail(context + "After recovery I wrote one more key and restarted again. A change was lost: "
                       + state_diff(got, want) + ". Writing after recovery must work.")
    finally:
        db.kill()
    shutil.rmtree(base, ignore_errors=True)
    return a


def count_steps(ctx, name, script, marks=()):
    """Run the script once with a sync log and no crash. Returns (total disk steps, [steps before command i
    for i in marks])."""
    base = ctx.tmp / name
    folder = base / "db"
    sync_log = base / "sync.log"
    base.mkdir(parents=True, exist_ok=True)
    env = fault_env(sync_log)
    db = Db(ctx, folder, env=env)
    seen = {}
    try:
        for i, line in enumerate(script):
            if i in marks:
                seen[i] = disk_steps(sync_log)
            db.ask(line)
        total = disk_steps(sync_log)
    finally:
        db.kill()
    shutil.rmtree(base, ignore_errors=True)
    return total, seen


def damage_case(ctx, tag, damaged, allowed, keys, what):
    """Start the program on a folder whose wal.log is `damaged`. Its data must be one of the states in `allowed`
    (list of (label, dict)). Then write one more key, kill it, start again: the key must be there."""
    base = ctx.tmp / tag
    folder = base / "db"
    folder.mkdir(parents=True)
    (folder / "wal.log").write_bytes(damaged)
    db = Db(ctx, folder, hist=[])
    try:
        got = db.state(keys)
        diffs = [(label, state_diff(got, want)) for label, want in allowed]
        if all(d for _, d in diffs):
            first = diffs[0][1]
            more = "" if len(diffs) == 1 else f" (also not what it was {diffs[1][0]}: {diffs[1][1]})"
            raise Fail(f"{what} Your program started, but its data was wrong: {first}, which is not what it was "
                       f"{allowed[0][0]}{more}.")
        label, want = next((l, w) for (l, w), d in zip(allowed, diffs) if not d[1])
        extra_value = "after the damage " + tag
        db.expect("SET zz.new.key " + extra_value, "OK")
    finally:
        db.kill()
    db = Db(ctx, folder, hist=[])
    try:
        got = db.state(keys + ["zz.new.key"])
        want = dict(want)
        want["zz.new.key"] = extra_value
        if state_diff(got, want):
            raise Fail(f"{what} Your program started and gave the data of {label}. I then wrote one more key (`OK`) "
                       f"and restarted it: {state_diff(got, want)}. Writes after such a start must survive the next "
                       "restart (a damaged end of the log must be cut away, not left in front of new records).")
    finally:
        db.kill()
    shutil.rmtree(base, ignore_errors=True)


def damage_suite(ctx, wal, bounds, states, keys, extra_cuts=14, extra_changes=12, unit="change"):
    """wal: the bytes of a log made by `len(bounds)-1` units; bounds[i]: size of the file after unit i was answered
    (bounds[0]: size before any); states[i]: the data after unit i. Cuts the file at many places and changes single
    bytes; the program must start and show the data of the units before the damage (or one more)."""
    rng = ctx.rng
    size = len(wal)
    n = len(bounds) - 1
    cuts = {0, size - 1}
    for b in bounds:
        for d in (-1, 0, 1):
            if 0 <= b + d < size:
                cuts.add(b + d)
    for _ in range(extra_cuts):
        cuts.add(rng.randrange(0, size))
    changes = set()
    for i in range(1, n + 1):
        changes.add(bounds[i - 1])
        changes.add(bounds[i] - 1)
        changes.add(rng.randrange(bounds[i - 1], bounds[i]))
    for _ in range(extra_changes):
        changes.add(rng.randrange(0, size))
    tasks = []

    def units_text(k):
        return "before change number 1" if k == 0 else f"after {unit} number {k}"

    def where(p):
        k = max([i for i in range(n + 1) if bounds[i] <= p] or [0])
        return f"{unit} number {k + 1}" if k < n else "the end of the file"

    for p in sorted(cuts):
        if p in bounds:
            ks = [max(i for i in range(n + 1) if bounds[i] == p)]
        else:
            k = max([i for i in range(n + 1) if bounds[i] < p] or [0])
            ks = [k, min(k + 1, n)] if k + 1 <= n else [k]
        allowed = [(units_text(k), states[k]) for k in dict.fromkeys(ks)]
        what = (f"I cut wal.log from {size} to {p} bytes (the first {unit}s end at bytes "
                f"{', '.join(str(b) for b in bounds[1:7])}{', ...' if n > 6 else ''}; the cut is in {where(p)}).")
        tasks.append((f"cut{p}", wal[:p], allowed, what))
    for p in sorted(changes):
        k = max([i for i in range(n + 1) if bounds[i] <= p] or [0])
        ks = [k, min(k + 1, n)]
        allowed = [(units_text(k), states[k]) for k in dict.fromkeys(ks)]
        flip = rng.randrange(1, 256)
        damaged = bytearray(wal)
        damaged[p] ^= flip
        what = (f"I changed the byte at position {p} of wal.log (from {wal[p]} to {damaged[p]}); it lies in "
                f"{where(p)} (the first {unit}s end at bytes {', '.join(str(b) for b in bounds[1:7])}"
                f"{', ...' if n > 6 else ''}).")
        tasks.append((f"flip{p}", bytes(damaged), allowed, what))
    parallel([lambda t=t: damage_case(ctx, t[0], t[1], t[2], keys, t[3]) for t in tasks], workers=12)
    return len(tasks)


# ======================================================================== C: cluster stages

def fmt_entry(e):
    if not isinstance(e, dict):
        return repr(e)
    c = e.get("command") or {}
    bits = [c.get("op"), c.get("key"), c.get("value")]
    who = f" {c.get('client')}#{c.get('seq')}" if c.get("client") is not None else ""
    return f"t{e.get('term')}:" + " ".join(str(b) for b in bits if b is not None) + who


def fmt_body(body):
    if not isinstance(body, dict):
        return repr(body)
    kind = body.get("kind")
    if kind == "vote_request":
        return (f"vote_request(term {body.get('term')}, candidate {body.get('candidate')}, "
                f"last {body.get('last_index')}@{body.get('last_term')})")
    if kind == "vote_reply":
        return f"vote_reply(term {body.get('term')}, granted {body.get('granted')})"
    if kind == "append_request":
        ents = ", ".join(fmt_entry(e) for e in (body.get("entries") or [])[:4])
        if len(body.get("entries") or []) > 4:
            ents += ", ..."
        return (f"append_request(term {body.get('term')}, leader {body.get('leader')}, "
                f"prev {body.get('prev_index')}@{body.get('prev_term')}, entries [{ents}], commit {body.get('commit')})")
    if kind == "append_reply":
        return f"append_reply(term {body.get('term')}, ok {body.get('ok')}, match {body.get('match')})"
    return clip(json.dumps(body), 100)


def fmt_event(event):
    t = event.get("type")
    if t == "message":
        return f"from {event.get('from')}: {fmt_body(event.get('body'))}"
    if t == "client":
        bits = [event.get("op"), event.get("key"), event.get("value")]
        return (f"client {event.get('id')} ({event.get('client')}#{event.get('seq')}) "
                + " ".join(str(b) for b in bits if b is not None))
    return str(t)


def fmt_out(out):
    t = out.get("type")
    if t == "send":
        return f"send to {out.get('to')}: {fmt_body(out.get('body'))}"
    if t == "reply":
        if out.get("ok"):
            return f"reply {out.get('id')}: ok, value {out.get('value')!r}"
        return f"reply {out.get('id')}: not ok, leader {out.get('leader')}"
    if t == "status":
        return (f"status: {out.get('role')} term {out.get('term')} leader {out.get('leader')} "
                f"last_index {out.get('last_index')} commit {out.get('commit')}")
    return clip(json.dumps(out), 100)


class Trace:
    """A short readable history of what happened, shown in failure messages."""

    def __init__(self):
        self.lines = []

    def add(self, text):
        self.lines.append(text)
        if len(self.lines) > 400:
            del self.lines[:200]

    def tail(self, n=14):
        lines = self.lines[-n:]
        return "\n".join(lines)

    def note(self, message, n=14):
        return f"{message}\nWhat happened (oldest first):\n{self.tail(n)}"


class Node:
    """A running `node ID IDS DIR`. feed() sends one event and returns the list of outputs before `done`."""

    def __init__(self, ctx, nid, ids, folder, trace=None, env=None, allow_death=False, timeout=15):
        self.ctx, self.nid, self.ids, self.folder = ctx, nid, list(ids), Path(folder)
        self.trace = trace if trace is not None else Trace()
        self.timeout = timeout
        self.dead = False
        self.session = ctx.start("node", nid, ",".join(str(i) for i in ids), folder, env=env)
        first = self.session.receive(max(timeout, STARTUP_TIMEOUT))
        if first is None:
            if allow_death:
                self.dead = True
                return
            raise Fail(self.trace.note(f"Your program (node {nid}) ended before it printed ready."), '{"type": "ready"}',
                       self.session.errors())
        try:
            ok = json.loads(first) == {"type": "ready"}
        except ValueError:
            ok = False
        if not ok:
            raise Fail(self.trace.note(f"The first line of node {nid} must be {{\"type\": \"ready\"}}."),
                       '{"type": "ready"}', clip(first))
        self.trace.add(f"node {nid} started")

    def feed(self, event, allow_death=False):
        """Send one event. Returns the outputs (dicts), or (outputs, finished) when allow_death."""
        shown = fmt_event(event)
        self.trace.add(f"node {self.nid} <- {shown}")
        outs = []
        if self.dead or not self.session.send(json.dumps(event)):
            if allow_death:
                self.dead = True
                return outs, False
            raise Fail(self.trace.note(f"Node {self.nid} had already ended when I sent `{shown}`."), "an answer",
                       self.session.errors())
        while True:
            line = self.session.receive(self.timeout) if not allow_death else self._receive_or_none()
            if line is None:
                self.dead = True
                if allow_death:
                    return outs, False
                raise Fail(self.trace.note(f"Node {self.nid} ended while I waited for its answer to `{shown}`."),
                           "outputs and then {\"type\": \"done\"}", self.session.errors())
            try:
                out = json.loads(line)
            except ValueError:
                raise Fail(self.trace.note(f"Node {self.nid} printed a line that is not JSON after `{shown}`."),
                           "one JSON object per line", clip(line)) from None
            if not isinstance(out, dict) or out.get("type") not in ("send", "reply", "status", "done"):
                raise Fail(self.trace.note(f"Node {self.nid} printed an output of an unknown type after `{shown}`."),
                           'type "send", "reply", "status" or "done"', clip(line)) from None
            if out["type"] == "done":
                return (outs, True) if allow_death else outs
            self.check_shape(out, line)
            outs.append(out)
            self.trace.add(f"node {self.nid} -> {fmt_out(out)}")

    def _receive_or_none(self):
        try:
            return self.session.receive(self.timeout)
        except Fail:
            raise

    def check_shape(self, out, line):
        t = out["type"]
        if t == "send":
            if not (isinstance(out.get("to"), int) and not isinstance(out.get("to"), bool)
                    and out["to"] in self.ids and out["to"] != self.nid):
                raise Fail(self.trace.note(f"Node {self.nid} sent a message to `{out.get('to')}`, which is not one "
                                           "of the other members."), f"`to` is one of {self.ids} except {self.nid}",
                           clip(line))
            if not isinstance(out.get("body"), dict) or "kind" not in out["body"]:
                raise Fail(self.trace.note(f"Node {self.nid} sent a message whose body is not an object with a `kind`."),
                           '{"type": "send", "to": N, "body": {"kind": ...}}', clip(line))
        elif t == "reply":
            if "id" not in out or not isinstance(out.get("ok"), bool):
                raise Fail(self.trace.note(f"Node {self.nid} printed a reply without `id` or a true/false `ok`."),
                           '{"type": "reply", "id": ..., "ok": true, "value": ...}', clip(line))
        elif t == "status":
            ok = (isinstance(out.get("term"), int) and isinstance(out.get("last_index"), int)
                  and isinstance(out.get("commit"), int) and out.get("role") in ("follower", "candidate", "leader"))
            if not ok:
                raise Fail(self.trace.note(f"Node {self.nid} printed a status that is missing a field or has a wrong "
                                           "type."), '{"type": "status", "id": 1, "role": "follower", "term": 4, '
                                                     '"leader": 2, "last_index": 9, "commit": 8}', clip(line))

    # --- small conveniences
    def tick(self, n=1):
        outs = []
        for _ in range(n):
            outs += self.feed({"type": "tick"})
        return outs

    def message(self, frm, body):
        return self.feed({"type": "message", "from": frm, "body": body})

    def client(self, rid, op, key=None, value=None, client="c1", seq=1):
        event = {"type": "client", "id": rid, "client": client, "seq": seq, "op": op, "key": key, "value": value}
        return self.feed(event)

    def status(self):
        outs = self.feed({"type": "status"})
        found = [o for o in outs if o["type"] == "status"]
        if len(found) != 1:
            raise Fail(self.trace.note(f"Node {self.nid} must answer a status request with exactly one status line."),
                       "one status line", f"{len(found)} status lines")
        return found[0]

    def kill(self):
        self.session.kill()
        self.dead = True


def sends(outs, kind=None, to=None):
    return [o for o in outs if o["type"] == "send" and (kind is None or o["body"].get("kind") == kind)
            and (to is None or o["to"] == to)]


def replies(outs):
    return [o for o in outs if o["type"] == "reply"]


def ent(term, op="SET", key="a", value="1", client="c1", seq=1):
    """A log entry as it appears in append_request."""
    if op in ("GET", "DEL"):
        value = None
    return {"term": term, "command": {"client": client, "seq": seq, "op": op, "key": key, "value": value}}


def entry_core(e):
    c = e.get("command") or {}
    return (e.get("term"), c.get("client"), c.get("seq"), c.get("op"), c.get("key"), c.get("value"))


class Probe:
    """Drives one real node while the test plays all other members by hand."""

    def __init__(self, ctx, nid, ids, folder=None, env=None, trace=None, name=None):
        self.ctx, self.nid, self.ids = ctx, nid, list(ids)
        self.others = [i for i in ids if i != nid]
        self.trace = trace or Trace()
        self.folder = Path(folder) if folder else ctx.tmp / (name or f"node{nid}-{len(ctx.sessions)}")
        self.env = env
        self.node = Node(ctx, nid, ids, self.folder, self.trace, env=env)
        self.ticks = 0

    def restart(self, env="same"):
        self.node.kill()
        self.node = Node(self.ctx, self.nid, self.ids, self.folder, self.trace, env=self.env if env == "same" else env)
        self.ticks = 0

    def bad(self, message, expected=None, actual=None):
        raise Fail(self.trace.note(message), expected, actual)

    # --- inputs
    def tick(self, n=1):
        outs = []
        for _ in range(n):
            self.ticks += 1
            outs += self.node.feed({"type": "tick"})
        return outs

    def msg(self, frm, body):
        return self.node.message(frm, body)

    def client(self, rid, op, key=None, value=None, client="c1", seq=1):
        return self.node.client(rid, op, key, value, client, seq)

    def status(self):
        return self.node.status()

    def expect_status(self, **want):
        st = self.status()
        for field, value in want.items():
            if st.get(field) != value:
                self.bad(f"I asked node {self.nid} for its status and `{field}` was wrong.", f"{field} = {value}",
                         f"{field} = {st.get(field)} (whole status: {fmt_out(st)})")
        return st

    # --- messages from fake members
    def vote_request(self, frm, term, last_index=0, last_term=0):
        """Sends a vote_request and returns the vote_reply (dict body) sent back to frm."""
        outs = self.msg(frm, {"kind": "vote_request", "term": term, "candidate": frm, "last_index": last_index,
                              "last_term": last_term})
        found = sends(outs, "vote_reply")
        if len(found) != 1 or found[0]["to"] != frm:
            self.bad(f"I sent a vote_request (term {term}) from member {frm}. The node must answer it with exactly one "
                     f"vote_reply sent to {frm}.", f"one vote_reply to {frm}",
                     "; ".join(fmt_out(o) for o in outs) or "no output")
        return found[0]["body"]

    def append(self, frm, term, prev_index, prev_term, entries, commit=0):
        outs = self.msg(frm, {"kind": "append_request", "term": term, "leader": frm, "prev_index": prev_index,
                              "prev_term": prev_term, "entries": entries, "commit": commit})
        found = sends(outs, "append_reply")
        if len(found) != 1 or found[0]["to"] != frm:
            self.bad(f"I sent an append_request (term {term}) from member {frm}. The node must answer it with exactly "
                     f"one append_reply sent to {frm}.", f"one append_reply to {frm}",
                     "; ".join(fmt_out(o) for o in outs) or "no output")
        return found[0]["body"]

    def expect_vote(self, frm, term, granted, last_index=0, last_term=0, why=""):
        body = self.vote_request(frm, term, last_index, last_term)
        if body.get("granted") is not granted:
            self.bad(f"Member {frm} asked for a vote in term {term} (its log ends at index {last_index}, term "
                     f"{last_term}). {why}".strip(), f"granted = {granted}", f"granted = {body.get('granted')}")
        return body

    def expect_append(self, frm, term, prev_index, prev_term, entries, ok, match=None, commit=0, why=""):
        body = self.append(frm, term, prev_index, prev_term, entries, commit)
        if body.get("ok") is not ok:
            self.bad(f"Member {frm} (leader of term {term}) sent an append_request with prev {prev_index}@{prev_term} "
                     f"and {len(entries)} entries. {why}".strip(), f"ok = {ok}", f"ok = {body.get('ok')}")
        want_match = (prev_index + len(entries) if ok else 0) if match is None else match
        if body.get("match") != want_match:
            self.bad(f"Member {frm} (leader of term {term}) sent an append_request with prev {prev_index}@{prev_term} "
                     f"and {len(entries)} entries. {why}".strip(), f"match = {want_match}", f"match = {body.get('match')}")
        return body

    # --- going through an election
    def to_candidate(self, limit=21, others=None):
        """Tick until the node starts an election. Returns (ticks used, outputs of that tick)."""
        for used in range(1, limit + 1):
            outs = self.tick()
            found = sends(outs, "vote_request")
            if found:
                return used, outs
        self.bad(f"I sent {limit} ticks and the node never became a candidate (no vote_request).",
                 "a vote_request to every other member within 20 ticks", "nothing")

    def candidate(self, limit=21):
        """Make the node a candidate. Returns its term."""
        _, outs = self.to_candidate(limit)
        st = self.status()
        if st["role"] != "candidate":
            self.bad("After sending vote_requests the node's status must say role candidate.", "role = candidate",
                     fmt_out(st))
        return st["term"]

    def elect(self, voters, limit=21):
        """Make the node a candidate and give it the votes of voters. Returns (term, outputs when it won)."""
        term = self.candidate(limit)
        outs = []
        for v in voters:
            outs = self.msg(v, {"kind": "vote_reply", "term": term, "granted": True})
        st = self.status()
        if st["role"] != "leader":
            self.bad(f"The node was a candidate in term {term} and got granted votes from members {voters}, "
                     "which is a majority with its own vote. It must become leader.", "role = leader", fmt_out(st))
        return term, outs

    def ack_all(self, term, upto, members=None):
        """Each listed member answers ok with match upto. Returns outputs of the last."""
        outs = []
        for m in members or self.others:
            outs = self.msg(m, {"kind": "append_reply", "term": term, "ok": True, "match": upto})
        return outs

    def log_matches(self, expect_terms, frm=None, term=None):
        """Probe the node's log with empty append_requests: for every index the right term is accepted and a wrong
        term is refused, and one more than the log is refused. expect_terms: list of terms, index 1.. .
        Uses `term` (default: the node's current term) from member frm. Nothing in the log changes."""
        st = self.status()
        frm = frm or self.others[0]
        term = term or st["term"]
        if st["last_index"] != len(expect_terms):
            self.bad(f"The node's log should have {len(expect_terms)} entries (terms {expect_terms}).",
                     f"last_index = {len(expect_terms)}", f"last_index = {st['last_index']}")
        for k, t in enumerate(expect_terms, 1):
            good = self.append(frm, term, k, t, [])
            if not good.get("ok"):
                self.bad(f"The node's log should have an entry of term {t} at index {k} (whole log: terms "
                         f"{expect_terms}). An append_request with prev {k}@{t} was refused.", "ok = True", "ok = False")
            wrong = self.append(frm, term, k, t + 1, [])
            if wrong.get("ok"):
                self.bad(f"The node's entry at index {k} has term {t}, but an append_request with prev {k}@{t + 1} was "
                         f"accepted. (Whole log should be terms {expect_terms}.)", "ok = False", "ok = True")
        if self.append(frm, term, len(expect_terms) + 1, 1, []).get("ok"):
            self.bad(f"The node has {len(expect_terms)} entries but accepted a prev_index of {len(expect_terms) + 1}.",
                     "ok = False", "ok = True")


def head_check(probe, outs, to, term, leader, prev, prev_term, entries, commit=None, what="append_request"):
    """Check that outs holds one append_request to `to` with exactly these fields."""
    found = sends(outs, "append_request", to)
    if len(found) != 1:
        probe.bad(f"I expected exactly one {what} to member {to}.", f"one append_request to {to}",
                  "; ".join(fmt_out(o) for o in outs) or "no output")
    b = found[0]["body"]
    want = {"term": term, "leader": leader, "prev_index": prev, "prev_term": prev_term}
    for field, value in want.items():
        if b.get(field) != value:
            probe.bad(f"The {what} to member {to} has a wrong `{field}`.", f"{field} = {value}",
                      f"{field} = {b.get(field)} (message: {fmt_body(b)})")
    got = [entry_core(e) for e in b.get("entries", [])]
    exp = [entry_core(e) for e in entries]
    if got != exp:
        probe.bad(f"The {what} to member {to} has the wrong entries.", f"entries {[fmt_entry(e) for e in entries]}",
                  f"entries {[fmt_entry(e) for e in b.get('entries', [])]}")
    if commit is not None and b.get("commit") != commit:
        probe.bad(f"The {what} to member {to} has a wrong `commit`.", f"commit = {commit}",
                  f"commit = {b.get('commit')}")
    return b


# --------------------------------------------------------------------- a model of a follower

class FollowerModel:
    """What the contract says a member does with vote_request and append_request when it is not leader
    and no ticks come. Used as an oracle for random message streams."""

    def __init__(self, me, ids):
        self.me, self.ids = me, list(ids)
        self.term, self.voted = 0, None
        self.log = []  # entries as dicts
        self.commit = 0
        self.role, self.leader, self.leader_sure = "follower", None, True

    def copy(self):
        m = FollowerModel(self.me, self.ids)
        m.term, m.voted, m.log, m.commit = self.term, self.voted, list(self.log), self.commit
        m.role, m.leader, m.leader_sure = self.role, self.leader, self.leader_sure
        return m

    def restart(self):
        self.commit = 0
        self.role, self.leader, self.leader_sure = "follower", None, True

    def last_term(self):
        return self.log[-1]["term"] if self.log else 0

    def term_at(self, i):
        return self.log[i - 1]["term"] if i > 0 else 0

    def see_term(self, term):
        if term > self.term:
            self.term, self.voted = term, None
            self.role, self.leader, self.leader_sure = "follower", None, True

    def vote_request(self, body):
        self.see_term(body["term"])
        ok_log = (body["last_term"], body["last_index"]) >= (self.last_term(), len(self.log))
        grant = body["term"] == self.term and self.voted in (None, body["candidate"]) and ok_log
        if grant:
            self.voted = body["candidate"]
        return {"kind": "vote_reply", "term": self.term, "granted": grant}

    def append_request(self, body):
        self.see_term(body["term"])
        if body["term"] < self.term:
            return {"kind": "append_reply", "term": self.term, "ok": False, "match": 0}
        self.role = "follower"
        prev, entries = body["prev_index"], body["entries"]
        if prev > len(self.log) or self.term_at(prev) != body["prev_term"]:
            self.leader_sure = False
            return {"kind": "append_reply", "term": self.term, "ok": False, "match": 0}
        self.leader, self.leader_sure = body["leader"], True
        for offset, e in enumerate(entries):
            i = prev + 1 + offset
            if i <= len(self.log) and self.log[i - 1]["term"] != e["term"]:
                del self.log[i - 1:]
            if i > len(self.log):
                self.log.append(e)
        matched = prev + len(entries)
        self.commit = max(self.commit, min(body["commit"], matched))
        return {"kind": "append_reply", "term": self.term, "ok": True, "match": matched}

    def check_status(self, st, where, probe, upto_commit=True):
        want = {"role": self.role, "term": self.term, "last_index": len(self.log)}
        if upto_commit:
            want["commit"] = self.commit
        if self.leader_sure:
            want["leader"] = self.leader
        for field, value in want.items():
            if st.get(field) != value:
                probe.bad(f"{where} The node's status has a wrong `{field}`.", f"{field} = {value}",
                          f"{field} = {st.get(field)} (whole status: {fmt_out(st)})")


def compare_reply(probe, got, want, what):
    for field in ("term", "ok", "match", "granted"):
        if field in want and got.get(field) != want[field]:
            probe.bad(f"{what} The reply has a wrong `{field}`.", f"{field} = {want[field]} (reply {fmt_body(want)})",
                      f"{field} = {got.get(field)} (reply {fmt_body(got)})")


def report(name, value, unit, limit, floor):
    """The one INFO line every decision stage prints (other courses copy this format): the measured value, the
    limit the test enforces, the floor the learner computes, and the multiple of the floor. Printed to stderr."""
    multiple = value / floor if floor else float("inf")
    print(f"INFO {name}: {value} {unit} (limit {limit}, floor {floor}, {multiple:.2f}x the floor)", file=sys.stderr)


# ======================================================================== D: linearizability

INF = float("inf")


def apply_kv(state, kind, arg):
    """(new state, result) of one operation on one key. State is text or None."""
    if kind == "SET":
        return arg, None
    if kind == "DEL":
        return None, None
    if kind == "GET":
        return state, state
    total = str(int(state or 0) + int(arg))
    return total, total


def lin_key(ops, budget=400_000, apply=apply_kv, initial=None):
    """ops: list of dicts inv, resp (None if unanswered), kind, arg, result. Returns True/False
    (None if the search was cut off). The search is the one of Wing and Gong with Lowe's cache of
    visited states, as in Porcupine and Knossos; courses/crash-db/oracle/porcupine_check.py checks it
    against Porcupine's published histories. An unanswered operation may take effect at any time after
    it was sent, or never."""
    ops = sorted(ops, key=lambda o: (o["inv"], 0 if o["resp"] is not None else 1))
    n = len(ops)
    done_mask = sum(1 << i for i, o in enumerate(ops) if o["resp"] is not None)
    seen = set()
    resp = [o["resp"] if o["resp"] is not None else INF for o in ops]
    order = sorted(range(n), key=lambda i: resp[i])
    cut = [False]

    def dfs(mask, state):
        if mask & done_mask == done_mask:
            return True
        key = (mask, state)
        if key in seen:
            return False
        if len(seen) > budget:
            cut[0] = True
            return False
        seen.add(key)
        m = min(resp[i] for i in order if not mask >> i & 1)
        for i in order:
            if mask >> i & 1 or ops[i]["inv"] > m:
                continue
            new, result = apply(state, ops[i]["kind"], ops[i]["arg"])
            if ops[i]["resp"] is not None and result != ops[i]["result"]:
                continue
            if dfs(mask | 1 << i, new):
                return True
        return False

    sys.setrecursionlimit(max(sys.getrecursionlimit(), 5000))
    if dfs(0, initial):
        return True
    return None if cut[0] else False


def show_ops(ops, limit=14):
    rows = []
    for o in sorted(ops, key=lambda o: o["inv"])[:limit]:
        r = "no answer" if o["resp"] is None else f"answered {o['result']!r}"
        rows.append(f"{o['client']}#{o['seq']} {o['kind']}{'' if o['arg'] is None else ' ' + str(o['arg'])} "
                    f"(sent at step {o['inv']}, {r}{'' if o['resp'] is None else ' at step ' + str(o['resp'])})")
    return "\n".join(rows)


# ======================================================================== E: simulated clusters

class SimClient:
    def __init__(self, name):
        self.name = name
        self.seq = 0
        self.op = None  # current op dict
        self.sent_tick = -99
        self.target = None
        self.done = 0
        self.queue = []
        self.abandon = False


class Sim:
    """Runs real nodes (one process each) and plays the network, the clock and the clients.

    cfg keys: loss, dup, dmin, dmax (message delay in ticks), client_loss, retry (clients repeat a request),
              retry_after (ticks), keys.
    """

    def __init__(self, ctx, ids, base=None, rng=None, faults=False, retry=False, keys=("a", "b", "c")):
        self.ctx, self.ids = ctx, list(ids)
        self.rng = rng or ctx.rng
        self.base = Path(base) if base else ctx.tmp / f"sim{len(ctx.sessions)}"
        self.trace = Trace()
        self.nodes = {i: None for i in ids}
        self.folder = {i: self.base / f"n{i}" for i in ids}
        self.sync_log = {i: self.base / f"sync{i}.log" for i in ids}
        self.faults = faults
        self.retry = retry
        self.keys = list(keys)
        self.now = 0
        self.step = 0
        self.net = []
        self.cfg = {"loss": 0.0, "dup": 0.0, "dmin": 1, "dmax": 2, "client_loss": 0.0, "retry_after": 25}
        self.cut_groups = None  # list of sets: members only talk inside their group
        self.status = {}
        self.max_term = {i: 0 for i in ids}
        self.leaders = {}  # term -> member
        self.grants = {}  # (member, term) -> candidate
        self.shadow = {i: [] for i in ids}
        self.entry_at = {}
        self.committed = {}
        self.commit_seen = {}
        self.clients = []
        self.ops = []  # every operation: dict
        self.by_id = {}
        self.rid = 0
        self.last_commit = {i: 0 for i in ids}
        self.crashes = 0
        self.starts = {i: 0 for i in ids}
        self.pending_restart = {}
        self.deliver_client = []
        self.armed = set()
        self.last_start = {}

    # ---- failures worth a message
    def bad(self, message, expected=None, actual=None):
        raise Fail(self.trace.note(f"(tick {self.now}) {message}", 16), expected, actual)

    # ---- nodes
    def start(self, nid, crash_at=0, when="before"):
        self.starts[nid] += 1
        if crash_at:
            self.armed.add(nid)
        else:
            self.armed.discard(nid)
        env = fault_env(self.sync_log[nid], crash_at, when, seed=self.rng.randrange(1, 1 << 30))
        node = Node(self.ctx, nid, self.ids, self.folder[nid], self.trace, env=env, allow_death=bool(crash_at))
        if node.dead:
            self.died(nid, node, True)
            return
        self.nodes[nid] = node
        self.status.pop(nid, None)

    def died(self, nid, node, power):
        node.kill()
        self.nodes[nid] = None
        self.crashes += 1
        self.status.pop(nid, None)
        if power:
            power_cut(self.folder[nid], self.sync_log[nid])
        self.trace.add(f"node {nid} stopped{' and power was cut' if power else ''}")

    def stop(self, nid, power=False):
        node = self.nodes[nid]
        if node is not None:
            self.died(nid, node, power)

    def up(self):
        return [i for i in self.ids if self.nodes[i] is not None]

    # ---- network
    def linked(self, a, b):
        if self.cut_groups is None:
            return True
        return any(a in g and b in g for g in self.cut_groups)

    def emit(self, frm, to, body):
        if self.rng.random() < self.cfg["loss"]:
            return
        copies = 2 if self.rng.random() < self.cfg["dup"] else 1
        for _ in range(copies):
            delay = self.rng.randint(self.cfg["dmin"], self.cfg["dmax"])
            self.net.append((self.now + delay, self.rng.random(), frm, to, body))

    def feed(self, nid, event):
        """Give one event to a node and process what it outputs. Returns outputs, or None if it died."""
        node = self.nodes[nid]
        if node is None:
            return None
        self.step += 1
        outs, finished = node.feed(event, allow_death=True)
        self.observe(nid, event, outs)
        if not finished:
            if event.get("type") == "message" and event["body"].get("kind") == "append_request":
                del self.shadow[nid][event["body"]["prev_index"]:]  # what it kept of its log is not known now
            self.trace.add(f"node {nid} stopped while handling the event")
            self.died(nid, node, self.faults and self.rng.random() < 0.7)
            return None
        return outs

    def observe(self, nid, event, outs):
        for out in outs:
            t = out["type"]
            if t == "send":
                body = out["body"]
                self.check_send(nid, out["to"], body)
                self.emit(nid, out["to"], body)
            elif t == "reply":
                self.on_reply(nid, out)
            elif t == "status":
                self.on_status(nid, out)
        if event.get("type") == "message" and event["body"].get("kind") == "append_request":
            for out in sends(outs, "append_reply"):
                if out["body"].get("ok"):
                    self.shadow_accept(nid, event["body"])

    # ---- checks on what nodes say
    def check_send(self, nid, to, body):
        kind = body.get("kind")
        if kind == "vote_reply" and body.get("granted"):
            # the candidate is the receiver
            key = (nid, body.get("term"))
            if self.grants.get(key, to) != to:
                self.bad(f"Node {nid} granted its vote in term {body.get('term')} to both member "
                         f"{self.grants[key]} and member {to}. A member votes once per term (also after a restart).")
            self.grants[key] = to
        if kind == "append_request":
            self.shadow_leader(nid, body)

    def terms_of(self, entries):
        return [e.get("term") for e in entries]

    def note_entries(self, prev, entries, who):
        for k, e in enumerate(entries):
            key = (prev + 1 + k, e.get("term"))
            core = entry_core(e)
            if self.entry_at.setdefault(key, core) != core:
                self.bad(f"Two different commands were sent for index {key[0]} of term {key[1]} (node {who}). "
                         "Within one term the leader must never change an entry.",
                         fmt_entry({"term": key[1], "command": dict(zip(('client', 'seq', 'op', 'key', 'value'),
                                                                         self.entry_at[key][1:]))}),
                         fmt_entry(e))

    def shadow_leader(self, nid, body):
        prev, entries = body["prev_index"], body.get("entries") or []
        self.note_entries(prev, entries, nid)
        sh = self.shadow[nid]
        self.check_committed(prev, body["prev_term"], entries, nid, body["term"])
        self.merge_shadow(sh, prev, body["prev_term"], entries, truncate=False, who=nid)

    def merge_shadow(self, sh, prev, prev_term, entries, truncate, who):
        if prev > 0:
            while len(sh) < prev:
                sh.append(None)
            if sh[prev - 1] is None:
                sh[prev - 1] = prev_term
            elif sh[prev - 1] != prev_term:
                self.bad(f"Node {who} used prev_term {prev_term} for index {prev}, but it had earlier shown a log "
                         f"with term {sh[prev - 1]} there.")
        for k, e in enumerate(entries):
            i = prev + 1 + k
            if i <= len(sh):
                if sh[i - 1] is not None and sh[i - 1] != e["term"]:
                    if truncate:
                        del sh[i - 1:]
                    else:
                        self.bad(f"Node {who} (a leader) sent term {e['term']} at index {i}, but its log had term "
                                 f"{sh[i - 1]} there. A leader never changes its own log.")
            while len(sh) < i - 1:
                sh.append(None)
            if i > len(sh):
                sh.append(e["term"])
            else:
                sh[i - 1] = e["term"]

    def shadow_accept(self, nid, body):
        prev, entries = body["prev_index"], body.get("entries") or []
        sh = self.shadow[nid]
        if prev > 0 and prev <= len(sh) and sh[prev - 1] is not None and sh[prev - 1] != body["prev_term"]:
            self.bad(f"Node {nid} said ok to an append_request with prev {prev}@{body['prev_term']}, but its log has "
                     f"term {sh[prev - 1]} at index {prev}. It must refuse (ok false) when prev_term does not match.")
        self.check_committed(prev, body["prev_term"], entries, nid, None)
        self.merge_shadow(sh, prev, body["prev_term"], entries, truncate=True, who=nid)

    def check_committed(self, prev, prev_term, entries, who, sender_term):
        """A leader of a term later than the one in which an entry was committed must hold that entry."""
        if sender_term is None:
            return

        def clash(i, term):
            return (i in self.committed and self.committed[i] != term and sender_term > self.commit_seen[i])

        if prev > 0 and clash(prev, prev_term):
            self.bad(f"A message from node {who} (leader of term {sender_term}) claims index {prev} has term {prev_term}, "
                     f"but members had committed an entry of term {self.committed[prev]} at that index earlier. A "
                     "committed entry must never be replaced.")
        for k, e in enumerate(entries):
            i = prev + 1 + k
            if clash(i, e["term"]):
                self.bad(f"A message from node {who} (leader of term {sender_term}) puts an entry of term {e['term']} at "
                         f"index {i}, but members had committed an entry of term {self.committed[i]} there earlier. A "
                         "committed entry must never be replaced.")

    def on_status(self, nid, st):
        self.status[nid] = st
        if st["role"] == "leader":
            other = self.leaders.setdefault(st["term"], nid)
            if other != nid:
                self.bad(f"Nodes {other} and {nid} were both leader in term {st['term']}. There must be at most one "
                         "leader per term.")
        if st["term"] < self.max_term[nid]:
            self.bad(f"Node {nid} is in term {st['term']}, but earlier it had shown term {self.max_term[nid]}. A "
                     "term must never go back (also not after a restart).")
        self.max_term[nid] = st["term"]
        if st["commit"] > st["last_index"]:
            self.bad(f"Node {nid} has commit {st['commit']} but only {st['last_index']} entries.")
        if st["commit"] < self.last_commit[nid] and self.starts[nid] == self.last_start.get(nid, self.starts[nid]):
            self.bad(f"Node {nid}'s commit went back from {self.last_commit[nid]} to {st['commit']} without a "
                     "restart. Commit never goes back.")
        self.last_commit[nid] = st["commit"]
        self.last_start[nid] = self.starts[nid]
        sh = self.shadow[nid]
        for i in range(1, st["commit"] + 1):
            t = sh[i - 1] if i <= len(sh) else None
            if t is None:
                continue
            old = self.committed.setdefault(i, t)
            self.commit_seen.setdefault(i, st["term"])
            if old != t:
                self.bad(f"Node {nid} has committed an entry of term {t} at index {i}, while another member committed "
                         f"an entry of term {old} at the same index. All members must commit the same entries.")

    def reset_commit_memory(self, nid):
        self.last_commit[nid] = 0

    # ---- clients
    def add_clients(self, n):
        for i in range(n):
            self.clients.append(SimClient(f"c{i + 1}"))

    def make_op(self, client):
        rng = self.rng
        client.seq += 1
        if client.queue:
            kind, key, arg = client.queue.pop(0)
        else:
            kind = rng.choices(["SET", "GET", "DEL", "ADD"], [2, 4, 1, 4])[0]
            key = rng.choice(self.keys)
            arg = str(rng.randint(0, 99)) if kind == "SET" else str(rng.randint(1, 9)) if kind == "ADD" else None
        op = {"client": client.name, "seq": client.seq, "kind": kind, "key": key, "arg": arg, "inv": None,
              "resp": None, "result": None, "tries": 0}
        self.ops.append(op)
        client.op = op

    def send_request(self, client, force_target=None):
        op = client.op
        if op["inv"] is None:
            self.step += 1
            op["inv"] = self.step
        op["tries"] += 1
        self.rid += 1
        rid = f"r{self.rid}"
        self.by_id[rid] = op
        known = [i for i in self.up()]
        if force_target is not None:
            target = force_target
        elif client.target in self.ids and self.rng.random() < 0.85:
            target = client.target
        else:
            target = self.rng.choice(self.ids)
        client.sent_tick = self.now
        if self.rng.random() < self.cfg["client_loss"] or target not in known or not self.linked_client(target):
            return
        event = {"type": "client", "id": rid, "client": client.name, "seq": op["seq"], "op": op["kind"], "key": op["key"],
                 "value": op["arg"] if op["kind"] in ("SET", "ADD") else None}
        self.deliver_client.append((self.now + self.rng.randint(0, 1), target, event))

    def linked_client(self, target):
        return True

    def on_reply(self, nid, out):
        op = self.by_id.get(out["id"])
        if op is None:
            self.bad(f"Node {nid} sent a reply for the request id {out['id']!r}, which I never sent.")
        if not out["ok"]:
            leader = out.get("leader")
            for c in self.clients:
                if c.op is op:
                    c.target = leader if leader in self.ids else None
                    if not self.retry:
                        c.abandon = True
                    else:
                        c.sent_tick = min(c.sent_tick, self.now - self.cfg["retry_after"] + 3)
            return
        value = out.get("value")
        if value is not None and not isinstance(value, str):
            self.bad(f"Node {nid} answered request {out['id']} with value {value!r}; a value is text or null.")
        if op["resp"] is None:
            self.step += 1
            op["resp"] = self.step
            op["result"] = value
            for c in self.clients:
                if c.op is op:
                    c.op = None
                    c.done += 1
        elif op["result"] != value:
            self.bad(f"The request {op['client']}#{op['seq']} ({op['kind']} {op['key']}) was answered twice with "
                     f"different values. A repeated request must get the first answer again.",
                     repr(op["result"]), repr(value))

    def client_step(self, new_ops=True):
        for c in self.clients:
            if c.abandon:
                c.abandon = False
                if c.op is not None and not self.retry:
                    c.op = None  # unanswered: it stays in the history as an operation with no answer
            if c.op is None:
                if c.queue and self.rng.random() < 0.5 or (new_ops and c.done < getattr(self, "per_client", 10 ** 9)
                                                          and self.rng.random() < 0.5):
                    self.make_op(c)
                    self.send_request(c)
            elif self.now - c.sent_tick >= self.cfg["retry_after"]:
                if self.retry:
                    self.send_request(c)
                else:
                    c.op = None  # give up; no repeat before stage 13

    # ---- the clock
    def tick(self, new_ops=True):
        self.now += 1
        due = [m for m in self.net if m[0] <= self.now]
        self.net = [m for m in self.net if m[0] > self.now]
        due.sort(key=lambda m: (m[0], m[1]))
        for _, _, frm, to, body in due:
            if self.nodes[to] is None or not self.linked(frm, to):
                continue
            self.feed(to, {"type": "message", "from": frm, "body": body})
        self.client_step(new_ops)
        ready = [m for m in self.deliver_client if m[0] <= self.now]
        self.deliver_client = [m for m in self.deliver_client if m[0] > self.now]
        for _, target, event in ready:
            if self.nodes[target] is not None:
                self.feed(target, event)
        order = self.up()
        self.rng.shuffle(order)
        for nid in order:
            self.feed(nid, {"type": "tick"})
        for nid in self.up():
            self.feed(nid, {"type": "status"})

    def leader_now(self):
        best = None
        for nid, st in self.status.items():
            if st["role"] == "leader" and (best is None or st["term"] > self.status[best]["term"]):
                best = nid
        return best

    def open_ops(self):
        return [c for c in self.clients if c.op is not None]

    def close(self):
        for nid in self.ids:
            if self.nodes[nid] is not None:
                self.nodes[nid].kill()

    # ---- the final judgement
    def check_linearizable(self):
        by_key = {}
        for op in self.ops:
            if op["inv"] is None:
                continue
            if op["resp"] is None and op["kind"] == "GET":
                continue  # an unanswered read changes nothing
            by_key.setdefault(op["key"], []).append(op)
        for key, ops in by_key.items():
            verdict = lin_key(ops)
            if verdict is None:
                # the checker's own search limit, not a fault of the learner's program
                raise RuntimeError(f"The linearizability checker ran out of search budget for key `{key}` "
                                   f"({len(ops)} requests). This is a problem with the course, not your code.")
            if verdict is False:
                self.bad(f"The answers given for key `{key}` cannot come from any single order of the requests that "
                         "also respects real time (some answer is wrong, or a confirmed write was lost). The requests "
                         f"for this key:\n{show_ops(ops, 16)}")
        return True


# ======================================================================== F: a whole troubled run

def chaos_run(ctx, ids, label, ticks, loss=0.15, dup=0.1, dmax=5, kill_rate=0.0, power=False, split_rate=0.0,
              crash_steps=False, clients=4, per_client=10, calm=300, retry=True, isolate_rate=0.0, scripted_isolation=False):
    """Real nodes, a bad network, kills and restarts; then a calm period in which everything must finish.
    Checks leaders per term, commits, all answers (linearizable) and that the cluster works again."""
    sim = Sim(ctx, ids, faults=power, retry=retry)
    rng = sim.rng
    for i in ids:
        sim.start(i)
    sim.cfg.update({"loss": loss, "dup": dup, "dmin": 1, "dmax": dmax, "client_loss": 0.1, "retry_after": 20})
    sim.per_client = per_client
    sim.add_clients(clients)
    heal_at = 0
    scripted_done = False
    try:
        for _ in range(40):
            sim.tick()
        for t in range(ticks):
            if kill_rate and rng.random() < kill_rate and len(sim.up()) > 0:
                victim = rng.choice(sim.up())
                sim.stop(victim, power=power and rng.random() < 0.6)
                sim.pending_restart[victim] = sim.now + rng.randint(4, 40)
            for nid, when in list(sim.pending_restart.items()):
                if when <= sim.now and sim.nodes[nid] is None:
                    del sim.pending_restart[nid]
                    if crash_steps and rng.random() < 0.5:
                        sim.start(nid, crash_at=rng.randint(1, 8), when=rng.choice(["before", "after"]))
                    else:
                        sim.start(nid)
                    if sim.nodes[nid] is None:  # it died right away
                        sim.pending_restart[nid] = sim.now + rng.randint(3, 15)
            if scripted_isolation and t >= 50 and sim.cut_groups is None and not scripted_done and sim.leader_now() is not None:
                scripted_done = True
                lone = sim.leader_now()
                sim.cut_groups = [{lone}, set(ids) - {lone}]
                heal_at = sim.now + 40
                for c in sim.clients[:3]:
                    if c.op is None:
                        c.queue.insert(0, ("ADD", rng.choice(sim.keys), "1"))
                        sim.make_op(c)
                    c.target = lone
                    sim.send_request(c, force_target=lone)
            if isolate_rate and sim.cut_groups is None and rng.random() < isolate_rate and sim.leader_now() is not None:
                lone = sim.leader_now()
                sim.cut_groups = [{lone}, set(ids) - {lone}]
                heal_at = sim.now + rng.randint(15, 45)
                for c in rng.sample(sim.clients, min(3, len(sim.clients))):
                    if c.op is None and c.done < per_client:
                        sim.make_op(c)
                    if c.op is not None:
                        c.target = lone
                        sim.send_request(c, force_target=lone)
            if split_rate and sim.cut_groups is None and rng.random() < split_rate:
                pool = list(ids)
                rng.shuffle(pool)
                k = rng.randint(1, len(ids) // 2)
                sim.cut_groups = [set(pool[:k]), set(pool[k:])]
                heal_at = sim.now + rng.randint(10, 40)
            if sim.cut_groups is not None and sim.now >= heal_at:
                sim.cut_groups = None
            sim.tick()
        # calm: every trouble ends
        sim.cut_groups = None
        sim.pending_restart.clear()
        for nid in ids:
            if nid in sim.armed and sim.nodes[nid] is not None:
                sim.stop(nid)
            if sim.nodes[nid] is None:
                sim.start(nid)
            if sim.nodes[nid] is None:
                sim.bad(f"{label}: member {nid} could not be started again after the trouble.")
        sim.cfg.update({"loss": 0.0, "dup": 0.0, "dmin": 1, "dmax": 2, "client_loss": 0.0})
        for t in range(calm):
            sim.tick()
            if not sim.open_ops() and all(c.done >= per_client for c in sim.clients):
                break
        else:
            stuck = [f"{c.name}#{c.op['seq']} {c.op['kind']} {c.op['key']}" for c in sim.open_ops()]
            sim.bad(f"{label}: {calm} ticks after all trouble ended some requests were still not answered "
                    f"({', '.join(stuck) or 'clients not finished'}). The cluster must work again once the trouble ends.",
                    "every request answered", f"{len(stuck)} unanswered")
        reader = SimClient("zz")
        reader.queue = [("GET", k, None) for k in sim.keys]
        sim.clients.append(reader)
        for t in range(calm):
            sim.tick(new_ops=False)
            if reader.done >= len(sim.keys):
                break
        else:
            sim.bad(f"{label}: after the trouble ended the final reads were not answered within {calm} ticks.")
        for _ in range(12):
            sim.tick(new_ops=False)
        leader = sim.leader_now()
        if leader is None:
            sim.bad(f"{label}: no leader at the end of the calm period.")
        want = sim.status[leader]["commit"]
        for nid in ids:
            if nid not in sim.status:
                sim.bad(f"{label}: member {nid} is not running at the end (it stopped by itself).")
            if sim.status[nid]["commit"] != want:
                sim.bad(f"{label}: at the end member {nid} has commit {sim.status[nid]['commit']} but the leader {leader} "
                        f"has {want}, although the network is calm. Members must learn the commit index from the leader.",
                        f"commit = {want}", f"commit = {sim.status[nid]['commit']}")
        sim.check_linearizable()
        return sim
    finally:
        sim.close()


# ======================================================================== F: compared with SQLite

def durable_writes_per_second(session, keys, values, count, who):
    """Send `count` SETs one at a time, each waiting for its OK, and return writes per second."""
    import time
    start = time.perf_counter()
    for i in range(count):
        line = f"SET {keys[i % len(keys)]} {values[i % len(values)]}"
        if not session.send(line):
            raise Fail(f"{who} ended during the speed test.", "OK", session.errors())
        answer = session.receive(30)
        if answer is None or answer.strip() != "OK":
            raise Fail(f"{who}: during the speed test I sent `{clip(line, 60)}`.", "OK",
                       "the program ended" if answer is None else clip(answer))
    return count / (time.perf_counter() - start)


def compare_with_sqlite(ctx, rounds=3, count=300):
    """Durable writes per second: the learner's `serve DIR` against SQLite (WAL, synchronous=FULL) behind the same
    protocol. Each round measures both, alternating who goes first. Returns (yours, sqlite, median ratio)."""
    from crux_test import Session
    rng = ctx.rng
    keys = [rand_key(rng, 8) for _ in range(200)]
    values = [rand_value(rng, 80, 120) for _ in range(64)]
    yours_db = Db(ctx, ctx.tmp / "speed-yours")
    folder = ctx.tmp / "speed-sqlite"
    theirs = Session([sys.executable, str(Path(__file__).resolve().parent / "sqlite_serve.py"), str(folder)],
                     ctx.tmp, "sqlite_serve.py")
    ctx.sessions.append(theirs)
    if (theirs.receive(STARTUP_TIMEOUT) or "").strip() != "READY":
        raise RuntimeError("The SQLite yardstick did not start. This is a problem with the course, not your code.")
    try:
        durable_writes_per_second(theirs, keys, values, 30, "SQLite")  # warm-up, not counted
        durable_writes_per_second(yours_db.session, keys, values, 30, "Your program")
        rows = []
        for r in range(rounds):
            if r % 2 == 0:
                t = durable_writes_per_second(theirs, keys, values, count, "SQLite")
                y = durable_writes_per_second(yours_db.session, keys, values, count, "Your program")
            else:
                y = durable_writes_per_second(yours_db.session, keys, values, count, "Your program")
                t = durable_writes_per_second(theirs, keys, values, count, "SQLite")
            rows.append((y / t, y, t))
    finally:
        yours_db.kill()
        theirs.kill()
    rows.sort()
    return rows[len(rows) // 2][1], rows[len(rows) // 2][2], rows[len(rows) // 2][0]
