## What you are building

You have a leader. Now it has work to do: take a client's change, put it in a **log** of its own, and make every follower's log the same as the leader's. This is the heart of Raft. A log is a list of entries, in order. If all members hold the same log, they can all build the same database from it. This stage is only about copying the log. Deciding when a change is safe, and answering the client, comes in stage 11.

Stages 7 to 9 stay as they are, with one change: `last_index` and `last_term` in your `vote_request` now describe your real log. The log lives in memory in this stage; stage 12 puts it on disk.

## The idea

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

## Your task

Leader side:

1. A client line sent to the leader adds an entry, with the current term and the copied fields, to the end of its log. The leader then sends append_requests to every other member at once. It does not reply to the client yet. A member that is not the leader replies `ok` false, with `"leader"` set to the known leader id or `null`.
2. When a leader is elected, every other member starts with `next` equal to the leader's `last_index + 1`, and `match` equal to 0.
3. Heartbeats (at least every 3 ticks) now carry the entries from `next` too, not only empty lists.
4. A failed `append_reply` of the leader's own term lowers `next` for that member and sends again at once, but never below 1. A successful one updates `match` and `next`, as above. Replies of other terms are ignored, apart from the higher-term rule of stage 8.

Follower side, for an `append_request` of a valid term (the stage 9 rules still apply):

1. If the log has no entry at `prev_index`, or its term there differs from `prev_term`, the answer is `ok` false, `match` 0.
2. Otherwise the entries are checked one by one, starting at index `prev_index + 1`. An entry that conflicts is removed together with everything after it. Entries that are missing are added. Matching entries, and anything after them, are not touched.
3. The answer is `ok` true with `match` equal to `prev_index + len(entries)`.
4. `status` shows `last_index` as the number of entries in the log, for every role.

The log is never shrunk in this course, except for removing conflicting entries. The members of a cluster cannot change either.

## How it is tested

The test makes a leader take requests and checks the `append_request` lines you send: `prev_index`, `prev_term` and `entries`. It feeds followers with old, extra and conflicting entries, and with late, repeated and out-of-order messages, and checks `ok`, `match` and `last_index`. It checks that followers with old or extra entries end up equal to the leader once the leader's entries reach them.

## Common mistakes

- Replacing the whole follower log with the message. A late old message then destroys good entries.
- Removing entries after `prev_index` without checking for a conflict.
- Counting `match` wrongly: it is `prev_index + len(entries)`, not the length of the follower's log.
- Not sending again at once after a refusal. The rule says at once, not at the next heartbeat.
- Letting `next` fall to 0 or below.
- Taking `prev_term` from the wrong index. It is the term of entry `prev_index` (0 for entry 0).

## How real systems do it

Stepping back one entry per round trip is simple but slow when a follower is far behind, because each refusal costs a network round trip. The Raft paper describes a faster way: the follower sends back the term of the conflicting entry and the first index of that term, so the leader can skip whole runs of entries at once. The trade-off is more fields in each reply in exchange for fewer rounds to catch up. Real systems use some form of this to bring a new or lagging member up to date quickly.

## Explain it back

Why must a follower check `prev_index` and `prev_term` before it stores anything? Why is it safe to remove a follower's entries on a conflict, but not safe on a late message that matches? How much time does a follower that is far behind need with one-step backoff, and what would a conflict hint change?
