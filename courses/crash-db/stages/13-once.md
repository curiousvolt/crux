## What you are building

Your cluster now keeps its promises through crashes. One problem is left, and it comes from the client's side. A client sends `ADD n 5`. The leader commits it and sends the reply, but the reply is lost on the network. The client hears nothing. What should it do? If it does not try again, it does not know whether the change happened. If it does try again, the change may happen twice, and `n` becomes 10 instead of 5. In this stage you make a repeated request safe: each request takes effect **exactly once**, however many times it arrives.

Stages 7 to 12 stay as they are.

## The idea

The network can lose a request, or it can lose the reply. From the client's seat these look the same: silence. So a careful client resends. The system must make resending harmless.

The fix is to give every request a name that survives the resending. The `client` line already has three fields for it:

- `client`: the name of the client, such as `"c1"`.
- `seq`: the number of this request from that client: 1, 2, 3, and so on.
- `id`: the name of this particular try. A resend of the same request gets a new `id`, but the same `client` and `seq`.

A client has **one request open at a time**. It sends `seq` 5, waits for the answer, and only then sends `seq` 6. But it may send the same request again, as often as it likes, to any member. Before this stage, tests never repeat a request. From this stage on, they do.

What should the cluster remember? For each client, the **latest request number that has been applied, and the answer it gave**. When an entry is applied, look at the client's number:

- If the entry's `seq` is higher than the latest one: run the operation, then save the new `seq` and its answer.
- If it is not higher, it is a repeat: do not run it. Use the saved answer.

Here is a real run with `ADD`, which makes the problem plain. The client `c1` adds 5 to `n` twice, as two different requests (`seq` 1 and `seq` 2), and then sends request 2 once more, as the new try `r2b`:

```
IN  {"type": "client", "id": "r1", "client": "c1", "seq": 1, "op": "ADD", "key": "n", "value": "5"}
OUT {"type": "reply", "id": "r1", "ok": true, "value": "5"}
IN  {"type": "client", "id": "r2", "client": "c1", "seq": 2, "op": "ADD", "key": "n", "value": "5"}
OUT {"type": "reply", "id": "r2", "ok": true, "value": "10"}
IN  {"type": "client", "id": "r2b", "client": "c1", "seq": 2, "op": "ADD", "key": "n", "value": "5"}
OUT {"type": "reply", "id": "r2b", "ok": true, "value": "10"}
IN  {"type": "client", "id": "r3", "client": "c1", "seq": 3, "op": "GET", "key": "n", "value": null}
OUT {"type": "reply", "id": "r3", "ok": true, "value": "10"}
```

The repeat `r2b` got `"10"` again, the answer of the first time. It did not add a third 5, and a following GET still shows 10.

Where should this check live? There are two places, and you need the second one.

1. **When the leader receives the request.** If its saved table already holds that `seq` for that `client`, it can reply with the saved answer at once. This is quick, but it is not enough. A repeat can arrive while the first try is still on its way to being committed. Or a new leader may have the first try in its log as an old-term entry, not yet committed, not yet applied, so its table knows nothing. It then adds the repeat as a second entry. Now the log holds the request twice.
2. **When an entry is applied.** This catches everything, because every member applies the same log in the same order and keeps the same table. The second entry for the same `client` and `seq` is applied as a repeat: it does nothing and yields the saved answer. Both tries get their reply, each with its own `id`.

So do the check at apply time. The check at receive time is only a shortcut.

This also holds after a leader change and after a restart. The table is not saved to disk on its own. It is rebuilt when you apply the log from the start after a restart (stage 12), so it is back by the time it matters. The log contains the `client` and `seq` of every entry, which is why they were copied into each entry in stage 10.

## Your task

1. Keep a table in the store: for each `client`, the latest `seq` applied and its answer.
2. When an entry is applied, its `seq` is compared with the table. A higher `seq` runs the operation and updates the table. An equal or lower `seq` changes no data and returns the saved answer. Only one entry for a request ever changes data.
3. Replies to waiting requests come from the apply step, as in stage 11, so a repeated try gets its own reply with its own `id`.
4. Optional shortcut: when a leader receives a request whose `client` and `seq` equal the table's latest, it may reply at once with the saved answer, and add no entry.
5. A repeat that reaches a member that is not the leader gets `ok` false with the leader, as for any request.
6. A repeat of the client's latest request gets the first answer again, also after a leader change and after a restart. An older `seq` than the latest never needs handling, because a client has only one request open.
7. Everything from stages 7 to 12 stays true. In particular the answer to `GET` is still taken from the log.

## How it is tested

The test sends requests with `ADD`, which shows a double effect plainly, then repeats the latest request to the leader and to followers, at once and after delays, while it kills the leader, restarts members, and loses, delays and repeats messages. It checks that the final values are as if each request ran once, and that a repeat gets the first answer. The limits of the course apply: the members never change and the log is never shrunk.

## Common mistakes

- Doing the check only at receive time. A repeat that arrives while the first try is still being committed slips through.
- Dropping the repeat so that the client gets no reply at all. The repeat needs an answer.
- Applying the same `seq` again because the table was kept only in memory and not rebuilt after a restart.
- Remembering the `seq` but not the answer. Then you cannot give the first answer again.
- Using `id` instead of `client` and `seq`. The `id` changes with each try.
- Counting a repeat as a new request because it came from a different member.

## How real systems do it

Raft's paper gives each client a session with serial numbers, and the state machine keeps the last answer for each client, so a retried command runs once. The table is part of the state, so it must also be saved in snapshots, or a retry after a restart could run twice. The trade-off is memory: one entry per client grows without limit unless old sessions are removed. Real systems choose how long to keep a client's entry, and a client that returns after that point must start a new session.

## Explain it back

Why is it not enough to check for repeats when the request arrives? Why is the table safe to keep in memory only, when it must still work after a restart? What happens to the table when the log is snapshotted, and what would happen to a client that retries after its entry was removed?
