## The situation

The leader sits in one city and a follower in another. The follower's machine was restarted, and it missed the last writes: 5 of them after a quick restart, 500 after a long one.

While it is behind, the cluster has no spare. If one more machine fails, a purchase that was confirmed could depend on a single copy. The shop accepts that for 3 seconds:

- A message and its answer take 100 milliseconds on this link. With **20 messages**, one after the other, 2 seconds are gone.
- In the third second the link can carry about 2,000 records of 250 bytes. For 500 missing records, that is **4 sent for each one missing**.

## The idea

The log is a numbered list of **entries**. An entry is one client request with the term in which the leader took it.

The leader does not know where a follower's log ends. It can only try. Every message says: "these entries come right after your entry number N, which has term T." The follower looks at its own entry N. If it is there and the term fits, the follower takes the new entries and says yes. If not, it says no, and nothing more.

A new leader starts with the hopeful guess that the follower has everything. If the answer is no, it goes back and asks about an earlier entry.

## The decision

How does the leader find the place where the logs part? These designs all work:

- **Double the step.** Go back 1, then 2, then 4, and send everything from there on each time. Few messages, and the entries in refused messages are wasted.
- **Double the step, but ask with an empty message.** Send entries only once the follower has said yes. One message more, far fewer entries.
- **Narrow it down.** After the first yes, halve the distance between the last yes and the last no until you know the exact place. Not one entry too many, and the most messages.

**Shortcuts that fail:** going back one entry at a time, going back a fixed number of entries, and sending the whole log.

## The floor

Two materials: **messages**, because each one waits for the link, and **entries**, because each one fills it.

Say a design knew by magic where the follower's log ends. How many messages would it need, and how many entries, for a gap of 5 and for a gap of 500? That is the floor for both.

Now predict your own design for a gap of 500. Write down the first few guesses the leader makes, and count until one of them is far enough back.

## The limits

| Cost | Limit | Who needs it |
|---|---|---|
| Messages, 5 and 500 entries behind | 20 | the 2 seconds for round trips |
| Entries, 5 and 500 entries behind | 4 for each missing one | the 1 second on the link |

**Question the requirement.** A "no" carries no reason. If the follower could add one number to it, which one would you ask for, and what would it do to both costs? The rules of this course do not allow it, so your step has to do that work.

## Your task

**The leader.** For each follower it keeps `next`, the first entry to send, and `match`, the last entry known to be the same. After an election, `next` is its own last entry plus 1 and `match` is 0.

1. A `client` line adds an entry to the leader's log, and the leader sends to every other member at once. It does not answer the client in this stage. A member that is not the leader answers `ok` false and names the leader it knows, or `null`.
2. An `append_request` has `prev_index`, which is `next - 1`, and `prev_term`, the term of that entry, or 0 for entry 0. Its `entries` are the first ones after it, up to the end of the log, or none while you are only asking.
3. After a refusal of its own term, the leader lowers `prev_index` and sends to that member again, at once. How far it goes back is your decision.
4. After an `ok`, it raises `match` to the reported value and never lowers it. If it was still looking for the place, it goes on at once: with the next question, or with the missing entries.
5. Heartbeats carry the entries from `next` on as well.

**The follower**, for a message of a valid term:

1. If it has no entry at `prev_index`, or that entry has another term, it answers `ok` false and `match` 0.
2. Otherwise it goes through the entries. If its own entry at a place has a **different term**, it removes that one and everything after it. It adds what is missing. Entries that match stay, and so does everything after them, because a late copy of a short, old message must not shorten the log.
3. It answers `ok` true, with `match` equal to `prev_index` plus the number of entries in the message.

`status` shows the number of entries as `last_index`. A `vote_request` now carries the real end of the candidate's log.

Each of these is one line in the program:

```
a client asks, and the leader copies five fields into the command:
{"type": "client", "id": "r1", "client": "c1", "seq": 1,
 "op": "SET", "key": "a", "value": "1"}

the leader sends the new entry to each follower:
{"type": "send", "to": 2, "body":
 {"kind": "append_request", "term": 1, "leader": 1,
  "prev_index": 0, "prev_term": 0, "commit": 0, "entries":
  [{"term": 1, "command": {"client": "c1", "seq": 1,
    "op": "SET", "key": "a", "value": "1"}}]}}

the follower takes it:
{"type": "send", "to": 1, "body":
 {"kind": "append_reply", "term": 1, "ok": true, "match": 1}}
```

`value` is `null` for `GET` and `DEL`. `seq` and `client` matter in stage 13; for now you only copy them.

## How it is tested

The test sends your follower good, late, repeated and conflicting messages and checks its log after each. Clusters of 3 and 5 then run on a network that loses, repeats and delays messages, and every log must end up like the leader's.

For the decision, your program leads with 600 entries. The test plays a follower that is 5 entries behind, and then one that is 500 behind. It counts your messages and the entries in them until the follower has everything.

## Measure it, then break it

Run the tests and compare the four numbers with your prediction. Then build one of the other designs and run again. The record needs the costs of both.

**Delete.** Look at one refused message. The follower threw all of it away except two numbers. What could you leave out of it?

**Break it.** Work out your design for a follower that is 50,000 entries behind. Does it break a limit, and how many seconds does it take? Then add up the time for both your designs at 500 behind, with 100 milliseconds for a message and 0.5 for an entry. Which wins? Change the link until the other one does.

## How real systems decide

- **Raft's authors** describe a faster way back, in which the follower's "no" says which term is in conflict. Then they add: "In practice, we doubt this optimization is necessary, since failures happen infrequently" ([the Raft paper](https://raft.github.io/raft.pdf), section 5.3).
- **HashiCorp's Raft** put the missing number into the reply all the same: after a refusal, the leader jumps to the follower's last entry plus 1 if that is lower than one step back ([replication.go](https://github.com/hashicorp/raft/blob/main/replication.go)).
- **etcd** lets the follower send a hint as well, and while it is looking for the place it sends one message at a time ([progress.go](https://github.com/etcd-io/raft/blob/main/tracker/progress.go)).

They removed the search instead of making it faster.

## Common mistakes

- Replacing the follower's whole log with the message. A late old message then destroys good entries.
- Removing entries after `prev_index` without a conflict.
- Reporting the length of the log as `match`, instead of `prev_index` plus the entries in this message.
- Waiting for the next heartbeat after a refusal instead of sending at once.
- Letting `next` fall below 1, or taking `prev_term` from the wrong entry.

## Explain it back

1. How many times the floor did each design cost at 5 behind and at 500? Why does a fixed step do well at one and badly at the other?
2. Why can no design here reach a single message?
3. Which design do you want on a link that is quick but expensive for each byte? And on one to the other side of the world?
4. A late, short message arrives twice. Why must the follower keep the entries after it?
