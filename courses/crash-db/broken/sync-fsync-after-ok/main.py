"""Crash-proof database. Base solution written from the contract only.

python main.py serve DIR            one machine (stages 1 to 6)
python main.py node ID IDS DIR      one Raft member (stages 7 to 14)
"""
import json
import os
import random
import struct
import sys
import zlib

KEYCHARS = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_.-")


# ---------------------------------------------------------------- a log of records, each with a checksum

class Wal:
    """File of records: 4 bytes length, 4 bytes crc32, payload."""

    def __init__(self, path):
        self.path = path
        self.file = None

    def read_all(self):
        """All good records. Cuts a damaged tail away."""
        records, good = [], 0
        try:
            with open(self.path, "rb") as f:
                data = f.read()
        except FileNotFoundError:
            data = b""
        pos = 0
        while pos + 8 <= len(data):
            size, crc = struct.unpack("<II", data[pos:pos + 8])
            end = pos + 8 + size
            if end > len(data):
                break
            payload = data[pos + 8:end]
            if zlib.crc32(payload) != crc:
                break
            try:
                records.append(json.loads(payload))
            except ValueError:
                break
            pos = end
            good = end
        if good < len(data):
            os.truncate(self.path, good)
            fd = os.open(self.path, os.O_RDWR | getattr(os, "O_BINARY", 0))
            os.fsync(fd)
            os.close(fd)
        return records

    def open(self):
        self.file = open(self.path, "ab", buffering=0)

    def close(self):
        if self.file:
            self.file.close()
            self.file = None

    def encode(self, record):
        payload = json.dumps(record, separators=(",", ":")).encode("utf-8")
        return struct.pack("<II", len(payload), zlib.crc32(payload)) + payload

    def add(self, record):
        self.file.write(self.encode(record))
        self.dirty = True


# ---------------------------------------------------------------- stages 1 to 6

def valid_key(key):
    return 1 <= len(key) <= 100 and all(c in KEYCHARS for c in key)


def valid_value(value):
    return 1 <= len(value) <= 1000 and all(32 <= ord(c) < 127 for c in value) and value == value.strip(" ")


class Store:
    def __init__(self, folder):
        os.makedirs(folder, exist_ok=True)
        self.folder = folder
        self.path = os.path.join(folder, "wal.log")
        self.tmp = os.path.join(folder, "wal.tmp")
        if os.path.exists(self.tmp):
            os.remove(self.tmp)
        self.wal = Wal(self.path)
        self.data = {}
        for record in self.wal.read_all():
            self.apply(record)
        self.wal.open()
        self.compacted = sum(len(Wal.encode(self.wal, [["S", k, v]])) for k, v in self.data.items())
        self.txn = None

    def apply(self, ops):
        for op in ops:
            if op[0] == "S":
                self.data[op[1]] = op[2]
            else:
                self.data.pop(op[1], None)

    def lookup(self, key):
        if self.txn is not None:
            for op in reversed(self.txn):
                if op[1] == key:
                    return op[2] if op[0] == "S" else None
        return self.data.get(key)

    def write(self, ops):
        if self.txn is not None:
            self.txn.extend(ops)
            return
        self.wal.add(ops)
        self.apply(ops)
        if os.path.getsize(self.path) > max(8192, 3 * self.compacted):
            self.compact()  # compact on our own once the log is 3 times what the last compaction left

    def compact(self):
        ops = [["S", k, v] for k, v in self.data.items()]
        self.wal.close()
        new = Wal(self.tmp)
        with open(self.tmp, "wb") as f:
            f.write(new.encode(ops) if ops else b"")
            f.flush()
            os.fsync(f.fileno())  # FSYNCNEW
        os.replace(self.tmp, self.path)  # REPLACE
        self.wal.open()
        self.compacted = os.path.getsize(self.path)

    def command(self, line):
        parts = line.split(" ", 2)
        cmd = parts[0]
        if cmd == "SET" and len(parts) == 3 and valid_key(parts[1]) and valid_value(parts[2]):
            self.write([["S", parts[1], parts[2]]])
            return "OK"
        if cmd == "GET" and len(parts) == 2 and valid_key(parts[1]):
            value = self.lookup(parts[1])
            return "NONE" if value is None else "VALUE " + value
        if cmd == "DEL" and len(parts) == 2 and valid_key(parts[1]):
            self.write([["D", parts[1]]])
            return "OK"
        if len(parts) == 1 and cmd == "BEGIN":
            if self.txn is not None:
                return "ERR already in a transaction"
            self.txn = []
            return "OK"
        if len(parts) == 1 and cmd == "COMMIT":
            if self.txn is None:
                return "ERR no transaction"
            ops, self.txn = self.txn, None
            if ops:
                self.write(ops)
            return "OK"
        if len(parts) == 1 and cmd == "ROLLBACK":
            if self.txn is None:
                return "ERR no transaction"
            self.txn = None
            return "OK"
        if len(parts) == 1 and cmd == "COMPACT":
            if self.txn is not None:
                return "ERR in a transaction"
            self.compact()
            return "OK"
        return "ERR bad command"


def serve(folder):
    store = Store(folder)
    out = sys.stdout
    out.write("READY\n")
    out.flush()
    for line in sys.stdin:
        line = line.rstrip("\r\n")
        try:
            answer = store.command(line)
        except Exception as error:  # never die on a command
            answer = "ERR " + type(error).__name__
        out.write(answer + "\n")
        out.flush()
        if getattr(store.wal, "dirty", False):
            os.fsync(store.wal.file.fileno())
            store.wal.dirty = False
    return 0


# ---------------------------------------------------------------- stages 7 to 14

class Machine:
    """The key-value state machine with the table of the latest request of each client."""

    def __init__(self):
        self.data = {}
        self.latest = {}  # client -> (seq, answer)

    def apply(self, cmd):
        """Returns (answer, new). Applies a command once."""
        client, seq = cmd.get("client"), cmd.get("seq")
        known = self.latest.get(client)
        if client is not None and known is not None:
            if seq == known[0]:
                return known[1]  # APPLYDUP
            if seq < known[0]:
                return None
        answer = self.execute(cmd)
        if client is not None:
            self.latest[client] = (seq, answer)
        return answer

    def execute(self, cmd):
        op, key, value = cmd["op"], cmd.get("key"), cmd.get("value")
        if op == "SET":
            self.data[key] = value
            return None
        if op == "DEL":
            self.data.pop(key, None)
            return None
        if op == "GET":
            return self.data.get(key)
        if op == "ADD":
            total = int(self.data.get(key) or 0) + int(value)
            self.data[key] = str(total)
            return str(total)
        return None


class Node:
    def __init__(self, me, ids, folder):
        os.makedirs(folder, exist_ok=True)
        self.me, self.ids = me, ids
        self.others = [i for i in ids if i != me]
        self.term, self.voted = 0, None
        self.log = []  # entries; index i is log[i - 1]
        self.wal = Wal(os.path.join(folder, "raft.log"))
        for record in self.wal.read_all():
            if record[0] == "term":
                self.term, self.voted = record[1], record[2]
            else:
                del self.log[record[1]:]
                self.log.extend(record[2])
        self.wal.open()
        self.pending_records = []
        self.role, self.leader = "follower", None
        self.commit, self.applied = 0, 0
        self.machine = Machine()
        self.waiting = {}  # log index -> [request ids]
        self.next, self.match, self.votes = {}, {}, set()
        self.reset_timer()
        self.heartbeat = 0
        self.out = []

    # --- helpers
    def reset_timer(self):
        self.timeout = random.randint(12, 22)
        self.elapsed = 0

    def last_term(self):
        return self.log[-1]["term"] if self.log else 0

    def term_at(self, index):
        return self.log[index - 1]["term"] if index > 0 else 0

    def save_term(self):
        self.pending_records.append(["term", self.term, self.voted])

    def save_log(self, prev, entries):
        self.pending_records.append(["log", prev, entries])

    def sync(self):
        for record in self.pending_records:
            self.wal.file.write(self.wal.encode(record))
        if self.pending_records:
            os.fsync(self.wal.file.fileno())  # FSYNC
        self.pending_records = []

    def send(self, to, body):
        self.out.append({"type": "send", "to": to, "body": body})

    def majority(self):
        return len(self.ids) // 2 + 1

    def become_follower(self, term, leader=None):
        if term > self.term:
            self.term, self.voted = term, None
            self.save_term()
            self.leader = None
        if self.role == "leader":
            self.waiting = {}
        self.role = "follower"
        if leader is not None:
            self.leader = leader

    # --- events
    def handle(self, event):
        self.out = []
        kind = event.get("type")
        if kind == "tick":
            self.on_tick()
        elif kind == "message":
            self.on_message(event["from"], event["body"])
        elif kind == "client":
            self.on_client(event)
        elif kind == "status":
            self.out.append({"type": "status", "id": self.me, "role": self.role, "term": self.term,
                             "leader": self.me if self.role == "leader" else self.leader,
                             "last_index": len(self.log), "commit": self.commit})
        self.sync()
        return self.out

    def on_tick(self):
        if self.role == "leader":
            self.heartbeat += 1
            if self.heartbeat >= 3:
                self.broadcast()
            return
        self.elapsed += 1
        if self.elapsed >= self.timeout:
            self.start_election()

    def start_election(self):
        self.term += 1
        self.voted = self.me
        self.save_term()
        self.role, self.leader = "candidate", None
        self.votes = {self.me}
        self.reset_timer()
        for other in self.others:
            self.send(other, {"kind": "vote_request", "term": self.term, "candidate": self.me,
                              "last_index": len(self.log), "last_term": self.last_term()})

    def become_leader(self):
        self.role, self.leader = "leader", self.me
        self.next = {i: len(self.log) + 1 for i in self.others}
        self.match = {i: 0 for i in self.others}
        self.waiting = {}
        self.broadcast()

    def broadcast(self):
        self.heartbeat = 0
        for other in self.others:
            self.send_append(other)

    def send_append(self, other):
        prev = self.next[other] - 1
        self.send(other, {"kind": "append_request", "term": self.term, "leader": self.me, "prev_index": prev,
                          "prev_term": self.term_at(prev), "entries": self.log[prev:], "commit": self.commit})

    def on_message(self, frm, body):
        kind = body.get("kind")
        term = body.get("term", 0)
        if term > self.term:
            self.become_follower(term)
        if kind == "vote_request":
            self.on_vote_request(frm, body)
        elif kind == "vote_reply":
            self.on_vote_reply(frm, body)
        elif kind == "append_request":
            self.on_append_request(frm, body)
        elif kind == "append_reply":
            self.on_append_reply(frm, body)

    def on_vote_request(self, frm, body):
        cand = body["candidate"]
        up_to_date = (body["last_term"], body["last_index"]) >= (self.last_term(), len(self.log))
        grant = body["term"] == self.term and self.voted in (None, cand) and up_to_date  # VOTECHECK
        if grant:
            if self.voted != cand:
                self.voted = cand
                self.save_term()
            self.reset_timer()
        self.send(frm, {"kind": "vote_reply", "term": self.term, "granted": grant})

    def on_vote_reply(self, frm, body):
        if self.role != "candidate" or body["term"] != self.term or not body["granted"]:
            return
        self.votes.add(frm)
        if len(self.votes) >= self.majority():
            self.become_leader()

    def on_append_request(self, frm, body):
        if body["term"] < self.term:
            self.send(frm, {"kind": "append_reply", "term": self.term, "ok": False, "match": 0})
            return
        self.become_follower(body["term"], body["leader"])
        self.leader = body["leader"]
        self.reset_timer()
        prev, entries = body["prev_index"], body["entries"]
        if prev > len(self.log) or self.term_at(prev) != body["prev_term"]:
            self.send(frm, {"kind": "append_reply", "term": self.term, "ok": False, "match": 0})
            return
        for offset, entry in enumerate(entries):
            index = prev + 1 + offset
            if index <= len(self.log) and self.log[index - 1]["term"] != entry["term"]:
                del self.log[index - 1:]
            if index > len(self.log):
                fresh = entries[offset:]
                self.log.extend(fresh)
                self.save_log(index - 1, fresh)
                break
        matched = prev + len(entries)
        if body["commit"] > self.commit:
            self.commit = max(self.commit, min(body["commit"], matched))
            self.apply_committed()
        self.send(frm, {"kind": "append_reply", "term": self.term, "ok": True, "match": matched})

    def on_append_reply(self, frm, body):
        if self.role != "leader" or body["term"] != self.term or frm not in self.next:
            return
        if not body["ok"]:
            self.next[frm] = max(1, 2 * self.next[frm] - len(self.log) - 2)  # twice as far back each time
            self.send_append(frm)
            return
        self.match[frm] = max(self.match[frm], body["match"])
        self.next[frm] = max(self.next[frm], body["match"] + 1)
        self.advance_commit()

    def advance_commit(self):
        for index in range(len(self.log), self.commit, -1):
            if self.log[index - 1]["term"] != self.term:  # OLDTERM
                break
            have = 1 + sum(1 for i in self.others if self.match[i] >= index)
            if have >= self.majority():
                self.commit = index
                break
        self.apply_committed()

    def apply_committed(self):
        while self.applied < self.commit:
            self.applied += 1
            answer = self.machine.apply(self.log[self.applied - 1]["command"])
            for rid in self.waiting.pop(self.applied, []):
                self.out.append({"type": "reply", "id": rid, "ok": True, "value": answer})

    def on_client(self, event):
        if self.role != "leader":
            self.out.append({"type": "reply", "id": event["id"], "ok": False, "leader": self.leader})
            return
        value = event.get("value") if event["op"] in ("SET", "ADD") else None
        command = {"client": event.get("client"), "seq": event.get("seq"), "op": event["op"],
                   "key": event.get("key"), "value": value}
        known = self.machine.latest.get(command["client"])
        if known is not None and known[0] == command["seq"]:  # QUICKDUP
            self.out.append({"type": "reply", "id": event["id"], "ok": True, "value": known[1]})
            return
        entry = {"term": self.term, "command": command}
        self.log.append(entry)
        self.save_log(len(self.log) - 1, [entry])
        self.waiting.setdefault(len(self.log), []).append(event["id"])
        self.broadcast()


def node(argv):
    me = int(argv[0])
    ids = [int(x) for x in argv[1].split(",")]
    node = Node(me, ids, argv[2])
    out = sys.stdout
    out.write(json.dumps({"type": "ready"}) + "\n")
    out.flush()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        results = node.handle(event)
        text = "".join(json.dumps(r) + "\n" for r in results)
        out.write(text + json.dumps({"type": "done"}) + "\n")
        out.flush()
    return 0


def main():
    args = sys.argv[1:]
    if len(args) == 2 and args[0] == "serve":
        return serve(args[1])
    if len(args) == 4 and args[0] == "node":
        return node(args[1:])
    print("usage: main.py serve DIR | node ID IDS DIR", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
