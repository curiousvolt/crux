## What you are building

The leader now has entries and the followers copy them. But when is an entry **safe**? If the leader tells a client "done" and then dies before anyone else has the entry, the change is lost and the client was lied to. In this stage you decide when an entry is **committed**, apply committed entries to a real key-value store, and answer the client only then.

Stages 7 to 10 stay as they are.

## The idea

Say a leader has entry 5 and three members in the cluster. Only the leader has it. If the leader now dies, a new leader will be chosen from the other two, and neither has entry 5. The entry is gone. Now say one follower has it too. Two of three members hold entry 5. Any new leader must get votes from a majority, and any majority of three includes at least one member that has entry 5. Remember the voting rule from stage 8: a member refuses a candidate with an older log. So the candidate that wins must have entry 5. This is why **an entry is committed when a majority of the members have it**. A committed entry will never be lost.

There is one more condition, and it is subtle: **the entry must be from the leader's current term.** When it commits an entry of its own term, all entries before it are committed along with it. But a leader must never commit an entry from an older term by counting copies alone. The Raft paper shows (in Figure 8) a sequence where an old-term entry is on a majority and is still overwritten later. So the leader waits until an entry of its own term has a majority. Because the new leader adds no empty entry when elected, entries from earlier terms stay uncommitted until the first client request of the new term reaches a majority.

How does the leader know which entries are on a majority? It has the `match` numbers from stage 10, one for each follower, and its own log length. Sort these numbers from high to low. The one at the position of the majority (the 2nd for three members, the 3rd for five) is an index that a majority has reached. If the entry at that index is of the current term, and it is higher than the current `commit`, then commit moves up to it.

Followers learn the commit number from the leader: every `append_request` has a `commit` field, which the leader fills with its own `commit`. A follower takes `min(commit, prev_index + len(entries))`. The second number is the last entry that this message proved to be equal to the leader's. A follower must never commit beyond entries it knows to match, because its log may have extra entries that the leader does not have. A follower never moves its commit down.

Then **apply**: the committed entries are run, in order, once each, on a **state machine**, which here is simply the dictionary of keys and values. Every member applies the same entries in the same order, so every member ends with the same data. The leader remembers which client request waits for which entry. When it applies that entry, it replies to the client.

The operations, which arrive in `op`:

| op | what it does | the reply `value` |
|---|---|---|
| `SET` | stores `value` under `key` | `null` |
| `DEL` | removes `key` (also if missing) | `null` |
| `GET` | reads `key` | the value, or `null` if missing |
| `ADD` | adds a whole number to the stored number | the new number as text |

For ADD, `value` is text like `"5"`. A missing key counts as 0. The result is stored and replied as text. The tests only use ADD on keys that hold whole numbers. `GET` goes through the log like the others. A read answered from the leader's memory could be wrong if it just lost its leadership without knowing; sending it through the log means a majority confirmed it.

Here are real replies from one run. The leader had committed and applied each entry before it answered:

```
IN  {"type": "client", "id": "r1", "client": "c1", "seq": 1, "op": "ADD", "key": "n", "value": "5"}
OUT {"type": "reply", "id": "r1", "ok": true, "value": "5"}
IN  {"type": "client", "id": "r2", "client": "c1", "seq": 2, "op": "ADD", "key": "n", "value": "5"}
OUT {"type": "reply", "id": "r2", "ok": true, "value": "10"}
IN  {"type": "client", "id": "r3", "client": "c1", "seq": 3, "op": "GET", "key": "n", "value": null}
OUT {"type": "reply", "id": "r3", "ok": true, "value": "10"}
IN  {"type": "client", "id": "r4", "client": "c1", "seq": 4, "op": "DEL", "key": "n", "value": null}
OUT {"type": "reply", "id": "r4", "ok": true, "value": null}
```

And here is the order of events for a single SET in a cluster of 3, again from a real run. After the client line, the leader sent the entry to both followers. The reply to the client came as soon as the **first** follower said `"ok": true, "match": 1`, since the leader plus one follower is 2 of 3. At that moment `status` showed:

```
{"type": "status", "id": 1, "role": "leader", "term": 1, "leader": 1, "last_index": 1, "commit": 1}
{"type": "status", "id": 2, "role": "follower", "term": 1, "leader": 1, "last_index": 1, "commit": 0}
```

The follower had the entry but did not yet know it was committed. After the next heartbeat, within 3 ticks, the message carried `"commit": 1`, and the follower's status became `"commit": 1` too.

## Your task

1. The leader moves its `commit` up when a majority has an entry of its current term, counting its own log. The leader sends its `commit` in every `append_request`.
2. A follower sets its `commit` from a valid `append_request`, as the larger of its old `commit` and `min(body.commit, prev_index + len(entries))`. This happens only after the consistency check of stage 10 has passed.
3. Whenever `commit` moves, the entries that are committed but not yet applied are applied in order, each exactly once, to the store. Keep the store in a small class of its own, for example in `machine.py`.
4. The leader replies `{"type": "reply", "id": ID, "ok": true, "value": V}` for each request whose entry has just been applied. It never replies before that.
5. If a leader steps down while requests are waiting, they are answered `ok` false with the new leader's id or `null`. The client will try again. `ok` false does not promise that the request did not happen, which stage 13 handles.
6. A request sent to a member that is not the leader gets `ok` false with that member's idea of the leader.
7. `status` shows the `commit` number.
8. After a restart, `commit` and the store start empty. That is handled in stage 12.

## How it is tested

The test sends requests to leaders in clusters of 3 and 5, with lost, late and repeated messages. It checks that a reply never comes before a majority has the entry, that a leader does not commit old-term entries on a count alone, that followers never commit past what they know, that all members apply the same operations in the same order, and the values of SET, DEL, GET and ADD.

## Common mistakes

- Committing as soon as the leader has written the entry. That is not safe.
- Counting copies of an old-term entry as enough.
- Setting a follower's commit to the leader's commit without the `min` rule.
- Applying twice. Keep one `applied` counter and move it forward only.
- Replying before applying.
- Answering GET from the dictionary without the log.

## How real systems do it

Right after a new leader is elected, the Raft paper has it commit a blank no-op entry of its own term. That one entry commits everything before it, so the cluster does not wait for the next client write. Reads in real systems often skip the log for speed, using ReadIndex or leases, which confirm leadership without writing an entry. This course sends GET through the log, which is slower but simple to reason about. The trade-off is latency against the simplicity of one ordered history.

## Explain it back

Why can a follower safely commit only up to `prev_index + len(entries)`? Why is a majority enough to call an entry safe? What problem does the current-term rule remove? What would the blank no-op entry fix that this course leaves open, and what does it cost to read through the log?
