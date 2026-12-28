## 1 The situation

Three members run a cluster. The leader sends its heartbeats over a network that is not steady: in the test, every other message is held for 4 ticks. A follower that hears nothing from its leader for 12 ticks starts an election, and a needless election refuses clients for a while. But heartbeats cost something too: every one is a message on the network, and a leader that sends them every tick uses many messages on an idle cluster.

So the leader must send often enough that a follower never hears nothing for 12 ticks, and no more often than that. Both are counted, so every machine gets the same answer.

## 2 The idea

Make a candidate able to win, and a leader able to lead. In this stage three members elect one leader, and when that leader disappears, a new one.

A candidate wins when it has votes from a **majority** of the cluster, counting its own. For 3 members a majority is 2. For 5 it is 3. In general it is the cluster size divided by 2, rounded down, plus 1. A majority matters because two majorities of the same group always share at least one member. That one member has voted only once in the term, so two candidates cannot both win the same term.

Count carefully: a vote counts only if it is a `vote_reply` with `"granted": true` **and** the current term. Each voter counts once, so a repeated reply must not add up twice. Your own vote is already one.

When the count reaches a majority, the candidate becomes the leader and sends an `append_request` to every other member at once. This message has two jobs. It carries log entries (none yet, so the list is empty) and it also says "the leader is alive". A message with no entries sent only for the second reason is called a **heartbeat**. As long as followers get one in time, their election timers are reset and they stay quiet.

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


### The material and the floor

The material here is **messages** and **ticks**. Each heartbeat is one message sent to one follower, and each follower must hear from the leader within a silence of 12 ticks. The network delays some messages, so a heartbeat can arrive later than it was sent.

The floor is the fewest heartbeats per follower that the silence rule allows over the 100 ticks of the test. Work it out before you write any code: the longest period between sends that still keeps every arrival inside the silence, with the delay of section 1 in mind. Then count the sends over 100 ticks. Write the arithmetic in the `## Floor` part of your decision record. The test prints the floor it uses when you run it (section 5), so you can check yourself.

## 3 The decision

The leader's sending schedule is yours to choose. Some designs that really work:

- **A fixed period, tight.** Send every few ticks. A follower never comes near the silence, and the leader sends many messages.
- **A fixed period, just inside the silence.** Send at the longest period that still keeps the delayed arrivals inside the silence. Fewest messages, but no margin: a longer delay than the test's would start needless elections.
- **A fixed period, with margin.** Send at a shorter period than the longest one, which keeps some room for a longer delay, at the cost of more messages.
- **Send on every tick.** Always the safest against silence, and the most expensive in messages.

Each design above is a real choice, and each costs something: messages, margin against a longer delay, or the simplicity of one number. Choose one, and say in your record what you traded. Keep the reason, and the numbers you measured, in the record.

## 4 The limits

The test is `decision_heartbeats` in `tests/s09.py`. The leader (member 1) is idle for 100 ticks. Each message it sends to a follower arrives after a delay of 0 or 4 ticks, alternately. Two counted limits, for each follower:

- **The longest silence must stay below 12 ticks**, counted from the election to the end of the run. A follower that hears nothing for 12 ticks starts an election.
- **The messages sent to one follower in the 100 ticks must be at most twice the floor.** A leader that sends more than that is wasting the network.

The rest of the stage is unchanged: a candidate needs a majority, the old-term rules hold, and a leader never starts an election.

Question the requirement. Who needs the 12-tick silence, and what breaks without it? Who needs the message limit, and what breaks without it? If the network were very slow and the messages were cheap, which of the two would you loosen first? Write that answer in your record under "When I would change my mind".

### What your program must do

1. The candidate keeps the set of members that said yes in its current election. It starts with itself.
2. A granted `vote_reply` of the current term, received while the member is a candidate, adds its sender to that set. When the set reaches a majority, the member becomes `leader`, sets `leader` to its own id, and sends an `append_request` to every other member at once.
3. The `append_request` body is `{"kind": "append_request", "term": YOURTERM, "leader": YOURID, "prev_index": 0, "prev_term": 0, "entries": [], "commit": 0}`. The log is still empty, so the zeros stay for now. Stages 10 and 11 give them meaning.
4. A leader sends append_requests to all others on its own schedule, which is your choice (section 3). A leader never starts an election.
5. An `append_request` with a term lower than the member's own gets `append_reply` with `"ok": false, "match": 0` and the member's own (higher) term. Nothing else changes.
6. An `append_request` with the member's term or a higher one makes the member follow `body.leader` (as a candidate or follower), restarts its waiting time with a new random value (your window, as in stage 7), and gets `"ok": true, "match": 0`. Every `append_reply` carries the member's own term, after any update. A candidate that gets an `append_request` from the leader of its own term gives up and follows.
7. `status` shows `leader` as the known leader of the current term, or `null`. A new term starts with `null` until a valid append_request shows who leads.
8. A leader that sees a higher term in any message steps down, as in stage 8, and restarts its waiting time.

## 5 Measure it

Run your solution and read the two INFO lines. Each shows the value, its limit, the floor and the multiple of the floor:

```
python3 cli/runner.py --course crash-db --stage leader --solution DIR
```

`DIR` is your solution folder. The first line is the messages to one follower; its floor is the one you computed. The second line is the longest silence; it is a check, not a count to optimise. Write both in your record. Then change your schedule and run again.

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

Delete before optimising: is every heartbeat needed, or only the one that stops a follower's timer? Name what you would remove before you tune the period. Break it: how long a delay could your schedule tolerate before a follower hears nothing for 12 ticks? Work it out on paper and write the answer in your record. It is a question, not a test.

## How it is tested

The test connects three members through a simulated network that it controls, ticks them, and checks that exactly one leader appears in a term, that the others follow it, and that after the leader is stopped, another is elected in a higher term. It sends old-term messages, repeats and late votes, and checks the replies. At no point may two leaders exist in one term.

## Common mistakes

- Counting a vote from an older term, or the same voter twice.
- Counting a refused vote.
- Forgetting to count your own vote. With 3 members you then need 3 yes votes.
- A leader that does not send heartbeats often enough. Followers time out and start elections all the time.
- Not resetting the election timer on a valid append_request. The follower then starts a needless election.
- Not answering an old-term append_request.

## How real systems decide

Real Raft libraries send heartbeats on a fixed interval that is much shorter than their election timeout, so a healthy leader never looks dead. Two of them say so in their documentation:

- etcd's tuning guide, https://etcd.io/docs/v3.5/tuning/: the heartbeat interval default is 100 milliseconds, and the guide advises a heartbeat interval of about 0.5 to 1.5 times the round-trip time between members.
- HashiCorp's Raft library, https://github.com/hashicorp/raft/blob/main/config.go: `HeartbeatTimeout` is the time a follower waits without contact from a leader before it attempts an election.

Both name the silence a follower waits for before an election. Your schedule is measured against the same silence, in ticks and messages.

## Explain it back

Answer in your own words, with the numbers from your runs:

1. Work out the floor for the scenario of section 4. Which schedule gives exactly the floor, and why does it pass the silence rule?
2. Which of the four designs in section 3 would you pick for a cluster across two data centres with a slow link? Which for a cluster on one switch?
3. Why does a heartbeat prevent a needless election, and what does a heartbeat cost on an idle cluster?
4. The test uses a delay of 4 ticks. What happens to your schedule if the real delay is 8 ticks, and what would you change first?
