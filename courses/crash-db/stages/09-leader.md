## The situation

The three members of the shop's database run in three cities. Most of the night nobody buys anything, and the leader has nothing to send but proof that it is alive.

That proof is not free. The company runs 2,000 such clusters over one shared link, and each may use 60 messages per follower in 100 ticks. Silence is not free either. Every election that nobody needed stops the checkout for a moment, and the operators accept no more than 5 in 5,000 ticks, about four minutes.

The network is the one from stage 7: a message takes 1 to 4 ticks, and about one in ten is lost.

## The idea

A candidate that gets votes from more than half of the members becomes leader. From then on it sends every follower a **heartbeat** again and again. Each one that arrives starts the follower's waiting time from zero.

A single lost heartbeat does no harm if another arrives in time. So what matters is how many chances a follower gets before its patience ends. There are two ways to give it more: the leader can send more often, or the follower can wait longer. One costs messages. The other costs time in every real failure, as you measured in stage 7.

## The decision

You choose two numbers together: how often the leader sends, and how long a follower waits. You may change what you chose in stage 7. If your members take turns, they find a new leader sooner, so you have more time to spend here.

- **Spend messages.** Send often and keep the waits short. Failures are noticed early, and the link carries more.
- **Spend time.** Send rarely and let the followers be patient. The link stays quiet, and each real failure lasts longer.
- **Something in between.** Some of each.

**Shortcuts that fail:** a heartbeat on every tick, and the rarest heartbeat that would do on a network that loses nothing.

## The floor

The material here is messages. Stage 7 says that the shop must have a new leader within 30 ticks. So no follower may be left without news for longer than 30 ticks, because by then it would already be too late. How many messages in 100 ticks does that need at the very least?

Every design here costs many times that floor. Before you run anything, write down what the extra messages buy.

Then predict. If you send every P ticks and one message in ten is lost, how often are two in a row lost in 5,000 ticks? And three?

## The limits

| Cost | Limit | Who needs it |
|---|---|---|
| Heartbeats to one follower in 100 ticks | 60 | the shared link |
| Needless elections in 5,000 ticks | 5 | the checkout, which stops at each one |
| Time without a leader after a real failure | 30 ticks, as in stage 7 | the checkout again |
| Longest silence your members survive | at least 9 ticks, as in stage 7 | everyone: the network has not changed |

**Question the requirement.** The second limit is 5, not 0. What would it cost to promise 0 on a network that loses messages?

## Your task

1. A candidate keeps the set of members that said yes in its current election. It starts with itself. A `vote_reply` counts only if it is granted, has the current term, and comes from a member not counted yet.
2. When the set holds more than half of the members (2 of 3, 3 of 5), the candidate becomes `leader`, sets `leader` to its own number, and sends an `append_request` to every other member at once.
3. A leader keeps sending `append_request`s to all others on the schedule you choose. It never starts an election.
4. An `append_request` with a term lower than the member's own is answered with `ok` false, `match` 0 and the member's own term. Nothing else changes.
5. One with the member's term or a higher one makes a follower or candidate follow `body.leader`. It starts a new waiting time and is answered with `ok` true and `match` 0. The answer carries the member's term after any update.
6. `status` shows the known leader of the current term, or `null`.
7. A leader that sees a higher term in any message steps down, as in stage 8, and chooses a new waiting time.

The log is still empty, so the other fields are 0 for now. Each of these is one line in the program:

```
the new leader sends, to member 2 and to member 3:
{"type": "send", "to": 2, "body":
 {"kind": "append_request", "term": 1, "leader": 1, "prev_index": 0,
  "prev_term": 0, "entries": [], "commit": 0}}

a follower answers:
{"type": "send", "to": 1, "body":
 {"kind": "append_reply", "term": 1, "ok": true, "match": 0}}

a member of term 3 answers a leader of term 2, which has been replaced:
{"type": "send", "to": 3, "body":
 {"kind": "append_reply", "term": 3, "ok": false, "match": 0}}
```

## How it is tested

The test joins your members through a network it controls. It sends old votes, repeated votes and old heartbeats, stops the leader, and checks that a new one is elected in a higher term and that no term ever has two.

Then it runs three members for 5,000 ticks on the network above. Nobody fails. It counts the heartbeats and the elections. Last, it measures the time without a leader again, as in stage 7.

## Measure it, then break it

Run the tests and compare them with your prediction. Then choose the opposite trade, spending messages where you spent time or the other way round, and run again. The record needs the costs of both designs.

You can also watch it live. `cluster.py`, in your folder, starts three members as real programs:

```
> status
  member 2: leader, term 1, entries 0, committed 0
  member 1: follower, term 1, entries 0, committed 0
  member 3: follower, term 1, entries 0, committed 0
> kill 2
  members running: [1, 3]
> status
  member 3: leader, term 2, entries 0, committed 0
  member 1: follower, term 2, entries 0, committed 0
```

**Delete.** From the next stage on, the leader sends real data. Any `append_request` with data also proves that the leader is alive. In which hours of the day can you remove heartbeats, and what would your schedule have to remember to do so?

**Break it.** Send more and more rarely until the needless elections pass the limit. How many heartbeats in a row must be lost at that point? Then say what happens to that number when the network loses one message in five.

## How real systems decide

- **etcd** sends every 100 milliseconds and waits 1,000, so a follower gets about ten chances. Its guide warns that sending too often only costs processor time and network ([etcd: tuning](https://etcd.io/docs/v3.5/tuning/)).
- **HashiCorp's Raft** ties the two numbers together: the leader sends at a random moment after a tenth of the follower's patience ([replication.go](https://github.com/hashicorp/raft/blob/main/replication.go), `HeartbeatTimeout / 10`).

## Common mistakes

- Counting a refused vote, a vote from an older term, or the same voter twice.
- Forgetting your own vote. A cluster of 3 then needs all three.
- Not choosing a new waiting time when a valid `append_request` arrives.
- Not answering an `append_request` of an old term. The old leader then never learns that it was replaced.

## Explain it back

1. Your leader sends many times the floor. What does each extra message protect against, and when is it wasted?
2. Give the three costs of both your designs. For which company would the one you rejected be right?
3. Why can two candidates never both get more than half of the votes in one term?
4. The link now loses one message in five. Which of your two numbers do you change first, and which limit do you reach?
