## What you are building

Members can ask for votes and answer them. Now they must count votes, and the winner must act as leader: tell the others "I am in charge", and keep telling them so that nobody starts a new election. In this stage three members elect one leader, and when that leader disappears, a new one.

Stages 7 and 8 stay as they are.

## The idea

A candidate wins when it has votes from a **majority** of the cluster, counting its own. For 3 members a majority is 2. For 5 it is 3. In general it is the cluster size divided by 2, rounded down, plus 1. A majority matters because two majorities of the same group always share at least one member. That one member has voted only once in the term, so two candidates cannot both win the same term.

Count carefully: a vote counts only if it is a `vote_reply` with `"granted": true` **and** the current term. Each voter counts once, so a repeated reply must not add up twice. Your own vote is already one.

When the count reaches a majority, the candidate becomes the leader and sends an `append_request` to every other member at once. This message has two jobs. It carries log entries (none yet, so the list is empty) and it also says "the leader is alive". A message with no entries sent only for the second reason is called a **heartbeat**. As long as followers get one in time, their election timers are reset and they stay quiet. If heartbeats stop, a follower times out and holds a new election.

Here is a real run of three members connected by a helper that delivers every message at once. Member 1 times out and asks. Members 2 and 3 grant their votes:

```
OUT 1 {"type": "send", "to": 2, "body": {"kind": "vote_request", "term": 1, "candidate": 1, "last_index": 0, "last_term": 0}}
OUT 1 {"type": "send", "to": 3, "body": {"kind": "vote_request", "term": 1, "candidate": 1, "last_index": 0, "last_term": 0}}
OUT 2 {"type": "send", "to": 1, "body": {"kind": "vote_reply", "term": 1, "granted": true}}
OUT 3 {"type": "send", "to": 1, "body": {"kind": "vote_reply", "term": 1, "granted": true}}
```

When member 1 has read the first yes, it has 2 of 3 votes, so it prints:

```
OUT 1 {"type": "send", "to": 2, "body": {"kind": "append_request", "term": 1, "leader": 1, "prev_index": 0, "prev_term": 0, "entries": [], "commit": 0}}
OUT 1 {"type": "send", "to": 3, "body": {"kind": "append_request", "term": 1, "leader": 1, "prev_index": 0, "prev_term": 0, "entries": [], "commit": 0}}
```

Each follower answers `{"kind": "append_reply", "term": 1, "ok": true, "match": 0}`.

A follower must also know when a message is old. Here is a real case. A follower of term 3 gets an `append_request` that says term 2. A leader of term 2 has been replaced and does not know it yet. The answer is a refusal that carries the follower's own, higher term, so the old leader can learn it and step down:

```
IN  {"type": "message", "from": 3, "body": {"kind": "append_request", "term": 2, "leader": 3, "prev_index": 0, "prev_term": 0, "entries": [], "commit": 0}}
OUT {"type": "send", "to": 3, "body": {"kind": "append_reply", "term": 3, "ok": false, "match": 0}}
```

When the term is current or higher, the message is valid. The follower follows that leader.

## Your task

Make a candidate able to win, and a leader able to lead.

1. The candidate keeps the set of members that said yes in its current election. It starts with itself.
2. A granted `vote_reply` of the current term, received while the member is a candidate, adds its sender to that set. When the set reaches a majority, the member becomes `leader`, sets `leader` to its own id, and sends an `append_request` to every other member at once.
3. The `append_request` body is `{"kind": "append_request", "term": YOURTERM, "leader": YOURID, "prev_index": 0, "prev_term": 0, "entries": [], "commit": 0}`. The log is still empty, so the zeros stay for now. Stages 10 and 11 give them meaning.
4. A leader sends append_requests to all others at least every 3 ticks, counted from the last time it sent them. A leader never starts an election.
5. An `append_request` with a term lower than the member's own gets `append_reply` with `"ok": false, "match": 0` and the member's own (higher) term. Nothing else changes.
6. An `append_request` with the member's term or a higher one makes the member follow `body.leader` (as a candidate or follower), restarts its waiting time with a new random value from 10 to 20, and gets `"ok": true, "match": 0`. Every `append_reply` carries the member's own term, after any update. A candidate that gets an `append_request` from the leader of its own term gives up and follows.
7. `status` shows `leader` as the known leader of the current term, or `null`. A new term starts with `null` until a valid append_request shows who leads.
8. A leader that sees a higher term in any message steps down, as in stage 8, and restarts its waiting time.

`cluster.py` is given to you. It is not part of the tests. It starts three of your members as real programs, sends them a tick every 20 milliseconds, and passes their messages along. Start it in the folder with your `main.py`:

```
python cluster.py
```

Type `status` to see every member. Type `kill 2` to stop member 2 and `start 2` to bring it back. Here is a real run. The leader was member 2. It was killed, member 3 took over in term 2, and when member 2 returned it became a follower:

```
> status
  member 3: follower, term 1, entries 0, committed 0
  member 1: follower, term 1, entries 0, committed 0
  member 2: leader, term 1, entries 0, committed 0
> kill 2
  members running: [1, 3]
> status
  member 3: leader, term 2, entries 0, committed 0
  member 1: follower, term 2, entries 0, committed 0
> start 2
  members running: [1, 2, 3]
> status
  member 1: follower, term 2, entries 0, committed 0
  member 3: leader, term 2, entries 0, committed 0
  member 2: follower, term 2, entries 0, committed 0
```

The leader and terms will differ in your runs. Its files go to a folder named `.data`, which the tests ignore. Until stage 11 the `set` and `get` commands of `cluster.py` do not work.

## How it is tested

The test connects three members through a simulated network that it controls, ticks them, and checks that exactly one leader appears in a term, that the others follow it, and that after the leader is stopped, another is elected in a higher term. It sends old-term messages, repeats and late votes, and checks the replies. At no point may two leaders exist in one term.

## Common mistakes

- Counting a vote from an older term, or the same voter twice.
- Counting a refused vote.
- Forgetting to count your own vote. With 3 members you then need 3 yes votes.
- A leader that does not send heartbeats often enough. Followers time out and start elections all the time.
- Not resetting the election timer on a valid append_request. The follower then starts a needless election.
- Not answering an old-term append_request.

## How real systems do it

Real Raft clusters send heartbeats far more often than the election timeout, so a healthy leader never looks dead. A leader that is cut off from the others can still get its term raised by a rejoining member, and a common refinement is a pre-vote step that checks whether an election could win before the term is raised. Ongaro's PhD thesis describes this pre-vote and a check-quorum rule, under which a leader steps down when it can no longer reach a majority. This course does not add them, so a member that was cut off can force a healthy leader to step down when it returns.

## Explain it back

Why can two candidates not both win in the same term? What does a heartbeat prevent? In this stage a member that returns with a much higher term makes the leader step down. Why is that safe, and what does a pre-vote step change about it?
