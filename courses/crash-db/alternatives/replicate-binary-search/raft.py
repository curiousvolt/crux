"""Stages 7 to 14: one member of a Raft cluster."""
import json
import random
import sys
from pathlib import Path

from machine import Machine
from wal import Log

HEARTBEAT = 3  # ticks between heartbeats (see the lesson of stage 9)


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
        self.step = {}   # leader: how far to step back on the next refusal; over 1 while it is looking
        self.refused = {}  # leader: the lowest prev_index each member refused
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
        self.timer = random.randint(12, 22)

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
            self.refused = {other: len(self.entries) + 1 for other in self.others}
            self.match = {other: 0 for other in self.others}
            self.send_entries_to_all()

    # Copying the log

    def send_entries_to_all(self):
        self.timer = HEARTBEAT
        for other in self.others:
            self.send_entries(other)

    def send_entries(self, other):
        before = self.next[other] - 1
        # while the leader is still looking for the end of the member's log, it asks with no entries
        entries = [] if self.step[other] > 1 else self.entries[before:]
        self.send(other, "append_request", leader=self.me, prev_index=before, prev_term=self.term_at(before),
                  entries=entries, commit=self.commit)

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
            self.refused[sender] = min(self.refused[sender], self.next[sender] - 1)
            middle = (self.match[sender] + self.refused[sender]) // 2 + 1
            back = self.next[sender] - step
            self.next[sender] = max(1, back) if self.match[sender] == 0 else max(self.match[sender] + 1, middle)
            return self.send_entries(sender)
        self.match[sender] = max(self.match[sender], body["match"])
        self.next[sender] = max(self.next[sender], self.match[sender] + 1)
        if self.step[sender] > 1:
            if self.refused[sender] - self.match[sender] > 1 and not body["match"] == len(self.entries):
                self.next[sender] = (self.match[sender] + self.refused[sender]) // 2 + 1
            else:
                self.step[sender], self.refused[sender] = 1, len(self.entries) + 1
                self.next[sender] = self.match[sender] + 1
            if self.next[sender] <= len(self.entries) or self.step[sender] > 1:
                self.send_entries(sender)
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
