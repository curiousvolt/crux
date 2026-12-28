## 1 The situation

Three members hold one log. The leader (member 1) takes writes. Member 2 was offline for a while and missed the last stretch: it has 100 of the 120 entries the leader has. Member 3 is up to date. Every message from the leader costs a network round trip, and every entry it sends costs bytes on a link that other traffic also uses. A cluster with a slow link to a far-behind member pays for every extra message and every repeated entry. The requirement comes from that link: the leader must not flood it while it catches a member up.

## 2 The idea

An **entry** is one client request plus the term in which the leader received it:

```
{"term": 1, "command": {"client": "c1", "seq": 1, "op": "SET", "key": "a", "value": "1"}}
```

Entries are numbered from 1. Number 0 means "before the first entry", and its term is also 0. The leader copies five fields from the client line into `command`: `client`, `seq`, `op`, `key` and `value`. (`seq` and `client` matter in stage 13. Just copy them.) `value` is `null` for GET and DEL.

Here is a real exchange. The leader (member 1) gets a client line, adds entry 1 to its log, and at once sends it to both followers:

```
IN  1 {"type": "client", "id": "r1", "client": "c1", "seq": 1, "op": "SET", "key": "a", "value": "1"}
OUT 1 {"type": "send", "to": 2, "body": {"kind": "append_request", "term": 1, "leader": 1, "prev_index": 0, "prev_term": 0, "entries": [{"term": 1, "command": {"client": "c1", "seq": 1, "op": "SET", "key": "a", "value": "1"}}], "commit": 0}}
OUT 1 {"type": "send", "to": 3, "body": {"kind": "append_request", "term": 1, "leader": 1, "prev_index": 0, "prev_term": 0, "entries": [{"term": 1, "command": {"client": "c1", "seq": 1, "op": "SET", "key": "a", "value": "1"}}], "commit": 0}}
OUT 2 {"type": "send", "to": 1, "body": {"kind": "append_reply", "term": 1, "ok": true, "match": 1}}
```

In this stage the leader does not reply to the client. The log now has one entry on every member, and `status` shows `"last_index": 1` on all of them.

The important part is the two fields **prev_index** and **prev_term**. A message with entries says: "these entries come right after entry number `prev_index`, whose term was `prev_term`." A follower accepts only if its own log really has an entry at `prev_index` with that term. Without this check, a follower with a gap would store the new entry in the wrong place. If the check fails, the follower answers `ok` false. If it passes, the follower stores the entries and answers `ok` true with `match` equal to `prev_index + len(entries)`: the index up to which it now agrees with the leader.

How does the leader know what to send to each follower? It keeps two numbers for each follower:

- `next`: the index of the next entry to send. When the leader is elected it guesses the best case: its own `last_index + 1`.
- `match`: the highest index known to be the same on that follower. It starts at 0.

Every `append_request` carries the entries from `next` to the end of the leader's log, with `prev_index = next - 1` and `prev_term` the term of that entry (0 if it is 0). If a follower answers `ok` false for a message of the leader's term, the guess was too optimistic. The leader lowers `next` for that follower by one and sends again **at once**. It repeats until the follower accepts. This is how a leader finds the point where a follower's log and its own part ways. When a follower answers `ok` true, the leader sets `match` to the reported value (never lower than before) and `next` to `match + 1`.

Now the follower side. A follower's log may contain entries from an old leader that never reached a majority. The new leader's log wins. The follower must remove its entries only where they **conflict**: where an entry at some index has a different term from the entry the leader sends for that index. It removes that entry and everything after it, then adds the leader's entries. If an entry at that index already has the same term, it is the same entry, and the follower keeps it and everything after it. This matters because messages can be late or repeated. A late copy of an old, shorter message must never remove entries that match.

A real case. A follower holds entries 1 and 2, both from term 1. A refusal first, for a message that starts after entry 5, which the follower does not have:

```
OUT {"type": "send", "to": 1, "body": {"kind": "append_reply", "term": 1, "ok": false, "match": 0}}
```

Then a late copy of a message that carries only entry 1. The answer is `ok` true with `"match": 1`, and the follower's `last_index` stays 2. Nothing was removed. Finally a new leader of term 2 sends entry 2 of term 2 after entry 1 of term 1. Entry 2 of term 1 conflicts and is replaced:

```
IN  {"type": "message", "from": 2, "body": {"kind": "append_request", "term": 2, "leader": 2, "prev_index": 1, "prev_term": 1, "entries": [{"term": 2, "command": {"client": "c1", "seq": 9, "op": "SET", "key": "k9", "value": "v"}}], "commit": 0}}
OUT {"type": "send", "to": 2, "body": {"kind": "append_reply", "term": 2, "ok": true, "match": 2}}
```

Leader side, in short: a client line adds an entry to the leader's log, and the leader sends append_requests to the other members. A member that is not the leader replies `ok` false, with `"leader"` set to the known leader id or `null`. When a leader is elected, every other member starts with `next` equal to the leader's `last_index + 1` and `match` equal to 0. Heartbeats (the leader's regular append_requests, see stage 9) carry the entries from `next` too, not only empty lists. A successful `append_reply` of the leader's term updates `match` and `next` as described above.

The part that is yours to decide is what happens after a refusal, and it is in section 3.

### The material and the floor

Two things are counted in this stage: **messages** (one append_request, one round trip) and **entries** (each entry carried in a message). Entries have a size too, but the test counts them, not bytes.

The floor is the least the job could possibly cost, from these two counts. Work it out before you write any code, from the case in section 1: how many entries are missing, and how many messages could carry them in the best case. Write the arithmetic in the `## Floor` part of your decision record. The lesson does not give you the answer; the test prints the floor it uses, and you can check your arithmetic against it when the INFO line appears in section 5.

Follower side, for an `append_request` of a valid term (the stage 9 rules still apply):

1. If the log has no entry at `prev_index`, or its term there differs from `prev_term`, the answer is `ok` false, `match` 0.
2. Otherwise the entries are checked one by one, starting at index `prev_index + 1`. An entry that conflicts is removed together with everything after it. Entries that are missing are added. Matching entries, and anything after them, are not touched.
3. The answer is `ok` true with `match` equal to `prev_index + len(entries)`.
4. `status` shows `last_index` as the number of entries in the log, for every role.

The log is never shrunk in this course, except for removing conflicting entries. The members of a cluster cannot change either.



## 3 The decision

A refusal means: "I do not have the entry before the one you sent." The leader must send again at once, to that member only, with an earlier `prev_index`, and the entries from `prev_index + 1` to its last index. How far back it goes each time is your choice. These designs really work, and each has its own cost:

- **One step at a time.** Each refusal lowers `next` by one. The simplest design. Its cost is the number of round trips when the member is far behind.
- **A fixed step.** Each refusal lowers `next` by a set number. Fewer round trips than one step, and it may resend entries the member already has.
- **Doubling.** The step grows after each refusal. Few round trips for a member that is far behind, and the resent entries stay bounded.
- **Restart from entry 1.** One refusal, then send the whole log. Very few round trips, but every entry is sent again, including those the member already has.

Every design above keeps the data right, because the follower's rules decide what it keeps. A wrong step can only waste messages and entries. So the decision is about cost. Choose the design you can defend for a real cluster, and give the reason in your record.

Questions to settle for yourself before you measure: which cost matters more on this link, round trips or repeated entries? Which of the four designs gives the best balance of the two? Could a design send fewer messages without sending any extra entries? What would you delete from a refused message first?

## 4 The limits

The test is in `tests/s10.py`, function `catch_up_limits`. Member 2 is played by the test, and it answers each append_request as the contract says. The test counts every append_request the leader sends to member 2 until member 2 has all 120 entries, and it adds up the entries those messages carry. Two limits, both counted:

- **At most 12 append_requests** to member 2 in total.
- **At most 80 entries** carried in those messages in total. That is 4 times the 20 entries member 2 was missing.

Question the requirement: who needs each limit, and what breaks without it? A limit on messages protects the round trips on a slow link. A limit on entries protects the link from repeated traffic. Which one would you drop first, and why? Write that answer in your record under "When I would change my mind".

The rest of stage 10 is unchanged: the follower rules, the leader's `next` and `match`, and the sending rules. Those checks accept any step size, as long as it lowers `next`.

## 5 Measure it

Run your design and read the two INFO lines. Each one shows the measured value, the limit, the floor, and the multiple of the floor:

```
python3 cli/runner.py --course crash-db --stage replicate --solution DIR
```

`DIR` is your solution folder. Compute the multiple of the floor for both numbers, write it in your record, and compare it with the limit. Then change one thing in your design and run again. Try this before and after each change: the multiple tells you where the cost goes.

Break it: take your design to the edge. Where would it fail if the member were further behind? You cannot change the test, so work the numbers on paper: with your step rule, how many messages and entries does a member 500 entries behind cost? Write the answer in your record. It is a question, not a test.

## 6 How real systems decide

Real implementations do not all step back the same way:

- HashiCorp's Raft library, `replication.go`: after a rejected append it sets `nextIndex` to the smaller of `nextIndex - 1` and the follower's reported last log index plus 1, never below 1. It also waits longer after repeated failures. Source: https://github.com/hashicorp/raft/blob/main/replication.go
- etcd's Raft library, `tracker/progress.go`: when a follower is being probed, `MaybeDecrTo` lowers `Next` using a hint from the follower (`matchHint`), not a fixed step. A TODO in the same file asks why the hint is not used in the replicate state. Source: https://github.com/etcd-io/raft/blob/main/tracker/progress.go

Both real libraries use a hint from the follower about where its log ends, which lets the leader jump straight there. This course's `append_reply` has no such field: it carries only `term`, `ok` and `match`. So in this course the speed must come from the step rule alone, and you accept the costs in section 3. Delete before optimising: the real systems first remove the hint's cost (it is one field in a reply the follower sends anyway), and only then tune the step.

## Common mistakes

- Replacing the whole follower log with the message. A late old message then destroys good entries.
- Removing entries after `prev_index` without checking for a conflict.
- Counting `match` wrongly: it is `prev_index + len(entries)`, not the length of the follower's log.
- Not sending again at once after a refusal. The rule says at once, not at the next heartbeat.
- Letting `next` fall to 0 or below.
- Taking `prev_term` from the wrong index. It is the term of entry `prev_index` (0 for entry 0).

## 7 Explain it back

Answer in your own words, with numbers from your runs:

1. Work out the floor for the case in section 1. What is the one number you could not reach with any design in this course, and why?
2. Which of the two limits (messages or entries) would you tighten first on a link that is cheap in round trips but expensive in bytes? Which design changes?
3. If a reply carried the follower's last index, which cost in section 3 would go down, and which would stay the same?
4. Name a real traffic pattern (a long outage, a new member, a slow link) that would make you change the limits of 12 messages and 80 entries, and say in which direction.
