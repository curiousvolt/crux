"""The data each member builds from the committed log."""


class Machine:
    def __init__(self):
        self.data = {}
        self.latest = {}  # client -> (seq, answer) of its latest request

    def apply(self, command):
        """Run one command once and return its answer."""
        seq, answer = self.latest.get(command["client"], (0, None))
        if command["seq"] <= seq:
            return answer
        answer = self.run(command["op"], command["key"], command["value"])
        self.latest[command["client"]] = (command["seq"], answer)
        return answer

    def run(self, op, key, value):
        if op == "SET":
            self.data[key] = value
        elif op == "DEL":
            self.data.pop(key, None)
        elif op == "ADD":
            self.data[key] = str(int(self.data.get(key, "0")) + int(value))
            return self.data[key]
        elif op == "GET":
            return self.data.get(key)
        return None


"""An append-only log. Each line is a checksum, a space and the record as JSON."""
import json
import os
import zlib


def pack(record):
    body = json.dumps(record, separators=(",", ":")).encode("ascii")
    return b"%08x %s\n" % (zlib.crc32(body), body)


def unpack(line):
    """The record in one line, or None if the line is damaged."""
    if not line.endswith(b"\n") or line[8:9] != b" ":
        return None
    body = line[9:-1]
    return json.loads(body) if line[:8] == b"%08x" % zlib.crc32(body) else None


class Log:
    def __init__(self, path):
        """Open the log, keep the records before the first damage and cut off the rest."""
        self.file = open(path, "a+b")
        self.file.seek(0)
        self.records = []
        good = 0
        for line in self.file:
            record = unpack(line)
            if record is None:
                break
            self.records.append(record)
            good += len(line)
        if good < os.fstat(self.file.fileno()).st_size:
            self.file.truncate(good)
            self.sync()
        self.file.seek(0, os.SEEK_END)

    def append(self, records):
        """Add records. When this returns they are on disk."""
        self.file.write(b"".join(pack(record) for record in records))
        self.sync()

    def sync(self):
        self.file.flush()
        os.fsync(self.file.fileno())

    def close(self):
        self.file.close()


"""Stages 1 to 6: a key-value store on one machine."""
import os
import re
import sys
from pathlib import Path



KEY = re.compile(r"[A-Za-z0-9_.-]{1,100}")
VALUE = re.compile(r"[!-~]([ -~]{0,998}[!-~])?")


COMPACT_RATIO = 3  # the log may grow to this many times the live data before it is compacted


class Store:
    """A log record is a list of changes [key, value]; value None means deleted."""

    def __init__(self, folder):
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / "wal.log"
        self.new_path = folder / "wal.new"
        self.new_path.unlink(missing_ok=True)  # left over from an unfinished COMPACT
        self.log = Log(self.path)
        self.data = {}
        self.open_changes = None  # a dict while a transaction is open
        for changes in self.log.records:
            self.apply(changes)
        self.log.records = None

    def apply(self, changes):
        for key, value in changes:
            if value is None:
                self.data.pop(key, None)
            else:
                self.data[key] = value

    def change(self, key, value):
        if self.open_changes is not None:
            self.open_changes[key] = value
        else:
            self.save([[key, value]])

    def save(self, changes):
        self.log.append([changes])
        self.apply(changes)
        # compact on our own once the log is COMPACT_RATIO times the live data
        if os.path.getsize(self.path) > max(8192, COMPACT_RATIO * self.live_bytes() + 4096):
            self.compact()

    def live_bytes(self):
        return sum(len(key) + len(value) for key, value in self.data.items())

    def get(self, key):
        if self.open_changes is not None and key in self.open_changes:
            return self.open_changes[key]
        return self.data.get(key)

    def commit(self):
        changes = [list(change) for change in self.open_changes.items()]
        self.open_changes = None
        if changes:
            self.save(changes)

    def compact(self):
        """Write the live data to a new log, then swap it in with one step."""
        new = Log(self.new_path)
        new.append([[[key, value]] for key, value in self.data.items()])
        new.close()
        self.log.close()
        os.replace(self.new_path, self.path)
        self.log = Log(self.path)
        self.log.records = None


def answer(store, line):
    name, _, rest = line.partition(" ")
    if name == "SET":
        key, _, value = rest.partition(" ")
        if KEY.fullmatch(key) and VALUE.fullmatch(value):
            store.change(key, value)
            return "OK"
    elif name in ("GET", "DEL") and KEY.fullmatch(rest):
        if name == "DEL":
            store.change(rest, None)
            return "OK"
        value = store.get(rest)
        return "NONE" if value is None else f"VALUE {value}"
    elif line == "BEGIN" and store.open_changes is None:
        store.open_changes = {}
        return "OK"
    elif line == "COMMIT" and store.open_changes is not None:
        store.commit()
        return "OK"
    elif line == "ROLLBACK" and store.open_changes is not None:
        store.open_changes = None
        return "OK"
    elif line == "COMPACT" and store.open_changes is None:
        store.compact()
        return "OK"
    return "ERR not a valid command here"


def serve(folder):
    store = Store(folder)
    print("READY", flush=True)
    for line in sys.stdin:
        print(answer(store, line.rstrip("\r\n")), flush=True)


"""Stages 7 to 14: one member of a Raft cluster."""
import json
import random
import sys
from pathlib import Path




HEARTBEAT = 8  # ticks: the longest period that keeps every follower from a 12-tick silence (see the lesson)


class Member:
    def __init__(self, me, members, folder):
        self.me = me
        self.others = [m for m in members if m != me]
        self.majority = len(members) // 2 + 1

        # Saved on disk before anything that depends on it is sent.
        self.term = 0
        self.voted_for = None
        self.entries = []  # entry number i is entries[i - 1]

        self.role = "follower"
        self.leader = None
        self.commit = 0
        self.applied = 0
        self.machine = Machine()
        self.votes = set()
        self.next = {}   # leader: the next entry to send to each member
        self.step = {}   # leader: how far to step back on the next refusal (doubles on each refusal)
        self.match = {}  # leader: the last entry each member is known to have
        self.waiting = {}  # leader: entry number -> id of the request to answer
        self.output = []
        self.unsaved = []

        Path(folder).mkdir(parents=True, exist_ok=True)
        self.disk = Log(Path(folder) / "raft.log")
        for record in self.disk.records:
            self.load(record)
        self.disk.records = None
        self.reset_timer()

    # Disk: a record is {"term", "vote"} or {"at", "entry"}; the second drops everything from `at` on.

    def load(self, record):
        if "at" in record:
            self.entries[record["at"] - 1:] = [record["entry"]]
        else:
            self.term, self.voted_for = record["term"], record["vote"]

    def save_term(self, term, vote):
        self.term, self.voted_for = term, vote
        self.unsaved.append({"term": term, "vote": vote})

    def save_entry(self, at, entry):
        self.entries[at - 1:] = [entry]
        self.unsaved.append({"at": at, "entry": entry})

    # Small helpers

    def term_at(self, index):
        return self.entries[index - 1]["term"] if index else 0

    def send(self, to, kind, **fields):
        self.output.append({"type": "send", "to": to, "body": {"kind": kind, "term": self.term, **fields}})

    def reply(self, id, ok, **fields):
        self.output.append({"type": "reply", "id": id, "ok": ok, **fields})

    def reset_timer(self):
        self.timer = random.randint(12, 20)

    def handle(self, event):
        """Deal with one input line and return what to print."""
        self.output = []
        getattr(self, "on_" + event["type"])(event)
        if self.unsaved:
            self.disk.append(self.unsaved)
            self.unsaved = []
        return self.output

    # Events

    def on_tick(self, event):
        self.timer -= 1
        if self.timer > 0:
            return
        if self.role == "leader":
            self.send_entries_to_all()
        else:
            self.start_election()

    def on_status(self, event):
        self.output.append({"type": "status", "id": self.me, "role": self.role, "term": self.term,
                            "leader": self.leader, "last_index": len(self.entries), "commit": self.commit})

    def on_client(self, event):
        if self.role != "leader":
            return self.reply(event["id"], False, leader=self.leader)
        seq, answer = self.machine.latest.get(event["client"], (0, None))
        if seq == event["seq"]:
            return self.reply(event["id"], True, value=answer)
        command = {name: event[name] for name in ("client", "seq", "op", "key", "value")}
        self.save_entry(len(self.entries) + 1, {"term": self.term, "command": command})
        self.waiting[len(self.entries)] = event["id"]
        self.send_entries_to_all()

    def on_message(self, event):
        body = event["body"]
        if body["term"] > self.term:
            self.save_term(body["term"], None)
            self.become_follower(None)
        getattr(self, "on_" + body["kind"])(event["from"], body)

    # Elections

    def become_follower(self, leader):
        if self.role == "leader":
            self.reset_timer()
            for id in self.waiting.values():
                self.reply(id, False, leader=leader)
            self.waiting = {}
        self.role, self.leader = "follower", leader

    def start_election(self):
        self.save_term(self.term + 1, self.me)
        self.role, self.leader = "candidate", None
        self.votes = {self.me}
        self.reset_timer()
        for other in self.others:
            self.send(other, "vote_request", candidate=self.me,
                      last_index=len(self.entries), last_term=self.term_at(len(self.entries)))

    def on_vote_request(self, sender, body):
        mine = (self.term_at(len(self.entries)), len(self.entries))
        granted = (body["term"] == self.term and self.voted_for in (None, body["candidate"])
                   and (body["last_term"], body["last_index"]) >= mine)
        if granted:
            if self.voted_for is None:
                self.save_term(self.term, body["candidate"])
            self.reset_timer()
        self.send(sender, "vote_reply", granted=granted)

    def on_vote_reply(self, sender, body):
        if self.role != "candidate" or body["term"] != self.term or not body["granted"]:
            return
        self.votes.add(sender)
        if len(self.votes) >= self.majority:
            self.role, self.leader = "leader", self.me
            self.next = {other: len(self.entries) + 1 for other in self.others}
            self.step = {other: 1 for other in self.others}
            self.match = {other: 0 for other in self.others}
            self.send_entries_to_all()

    # Copying the log

    def send_entries_to_all(self):
        self.timer = HEARTBEAT
        for other in self.others:
            self.send_entries(other)

    def send_entries(self, other):
        before = self.next[other] - 1
        self.send(other, "append_request", leader=self.me, prev_index=before, prev_term=self.term_at(before),
                  entries=self.entries[before:], commit=self.commit)

    def on_append_request(self, sender, body):
        if body["term"] < self.term:
            return self.send(sender, "append_reply", ok=False, match=0)
        self.become_follower(body["leader"])
        self.reset_timer()
        before = body["prev_index"]
        if before > len(self.entries) or self.term_at(before) != body["prev_term"]:
            return self.send(sender, "append_reply", ok=False, match=0)
        for at, entry in enumerate(body["entries"], before + 1):
            if at > len(self.entries) or self.term_at(at) != entry["term"]:
                self.save_entry(at, entry)
        match = before + len(body["entries"])
        self.advance(min(body["commit"], match))
        self.send(sender, "append_reply", ok=True, match=match)

    def on_append_reply(self, sender, body):
        if self.role != "leader" or body["term"] != self.term:
            return
        if not body["ok"]:
            step = self.step[sender]
            self.step[sender] = 2 * step
            self.next[sender] = max(self.match[sender] + 1, self.next[sender] - step)
            return self.send_entries(sender)
        self.step[sender] = 1
        self.match[sender] = max(self.match[sender], body["match"])
        self.next[sender] = max(self.next[sender], self.match[sender] + 1)
        on_majority = sorted([len(self.entries), *self.match.values()], reverse=True)[self.majority - 1]
        if self.term_at(on_majority) == self.term:
            self.advance(on_majority)

    def advance(self, commit):
        """Apply everything up to `commit` and answer the requests that were waiting for it."""
        self.commit = max(self.commit, commit)
        while self.applied < self.commit:
            self.applied += 1
            answer = self.machine.apply(self.entries[self.applied - 1]["command"])
            if self.applied in self.waiting:
                self.reply(self.waiting.pop(self.applied), True, value=answer)


def run_node(me, members, folder):
    member = Member(int(me), [int(m) for m in members.split(",")], folder)
    print('{"type": "ready"}', flush=True)
    for line in sys.stdin:
        for item in member.handle(json.loads(line)):
            print(json.dumps(item))
        print('{"type": "done"}', flush=True)


"""A key-value database that survives crashes, alone or as a cluster."""
import sys




if __name__ == "__main__":
    name, *args = sys.argv[1:]
    if name == "serve":
        serve(*args)
    elif name == "node":
        run_node(*args)
    else:
        sys.exit(f"Unknown command: {name}")
