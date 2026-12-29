## The situation

One machine can catch fire. From here on, three copies of your database run on three machines and keep the same data. One of them, the **leader**, takes all the writes. When its machine dies, nobody can write until the other two have chosen a new one.

A shop's checkout waits on this database. It gives up after 1.5 seconds and shows an error. The shop accepts some longer failures if the average stays below that. We count time in **ticks** of 50 milliseconds: 1.5 seconds is **30 ticks**.

The network between the machines is ordinary, which means bad. A message takes 1 to 4 ticks, and about one in ten never arrives.

## The idea

Each copy is a **member** of the **cluster**. The leader tells the others, the **followers**, that it is alive by sending a short message, a **heartbeat**, every 3 ticks.

A follower cannot see whether the leader is dead. All it knows is how long it has heard nothing. When that is longer than its **waiting time**, it stands for **election**: it becomes a **candidate** and asks the others to vote for it. Whoever gets more than half the votes leads. Each election has a number, the **term**, which only goes up.

Silence has two possible reasons, and from the outside they look the same: the leader is dead, or its messages are late. If two members stand at nearly the same moment, each votes for itself, neither gets more than half, and both must wait again.

## The decision

How long should a member wait? Longer than a healthy leader can be silent. Then there are two choices. The first is how much room to leave above that silence. Room forgives a worse network, and it costs time in every real failure. The second is how to keep two members from standing together:

- **A random wait from a narrow range.** Every failure is noticed early, but the two survivors often stand together.
- **A random wait from a wide range.** They rarely stand together, but some failures are noticed late.
- **Take turns.** Each member waits a fixed time longer than the one before it, so no two stand together. Every member must know the same order, also on the day when a machine is replaced.

Taking turns wins on the clock, and this test cannot show what the shared order costs. So the question is how many ticks you would pay to need no order at all.

**Shortcuts that fail:** the same fixed wait for everybody, and a shortest wait that a healthy leader can exceed.

## The floor

The material here is time. First find the **shortest safe wait**. The leader sends every 3 ticks. Say one heartbeat arrives as fast as it can, the next one is lost, and the one after that is as slow as it can be. How many ticks does the follower hear nothing? The wait must be longer.

Then find the **shortest time without a leader** that any design could reach: the shortest safe wait, then the question to another member and its answer, both as fast as the network can be.

Write that floor in the record. Then choose a design and predict its average time without a leader.

## The limits

| Cost | Limit | Who needs it |
|---|---|---|
| Time without a leader, average of 2,000 failures | 30 ticks | the checkout, which gives up after 1.5 seconds |
| Longest silence your members survive | at least the silence you just worked out | everyone: a needless election stops the writes for nothing |

**Question the requirement.** The first limit is an average. Who would want a limit on the worst case instead, and which of the designs would that person choose?

## Your task

Part 1's command `serve DIR` stays as it is. Add `node ID IDS DIR`, which runs one member:

```
python main.py node 1 1,2,3 data1
```

`1` is this member's number, `1,2,3` are all of them, and `data1` is a folder that you create now and use in stage 12.

Your program gets no clock and no network. A test plays both, so that every run can be repeated. Everything arrives on standard input as one line of JSON, and everything your program does goes out as lines of JSON. `{"type": "tick"}` means that one tick has passed.

1. Print `{"type": "ready"}` first. After each input line print the results, if any, and then `{"type": "done"}`, flushed.
2. Start as follower in term 0, with no leader and an empty log.
3. Choose a waiting time in whole ticks, and count ticks. When the count reaches it, start an election: add 1 to the term, become `candidate`, choose the next waiting time, start the count again, and send a `vote_request` to every other member.
4. If nothing comes of it, the next election starts after that wait, in a new term. No wait is longer than 60 ticks.
5. A heartbeat arrives as a `message` line whose `body` has the kind `append_request`. If its term is at least yours, take over its term, become follower, choose a new waiting time and start the count again. You need not answer it before stage 9, and you can ignore other messages until stage 8.
6. `status` is answered with one `status` line, and a `client` request is refused.

These are the lines. Each is one line in the program; they are broken here to fit the page.

```
the test sends:
{"type": "tick"}
{"type": "status"}
{"type": "client", "id": "r1", "client": "c1", "seq": 1,
 "op": "SET", "key": "a", "value": "1"}
{"type": "message", "from": 2, "body":
 {"kind": "append_request", "term": 1, "leader": 2, "prev_index": 0,
  "prev_term": 0, "entries": [], "commit": 0}}

your program prints:
{"type": "send", "to": 2, "body":
 {"kind": "vote_request", "term": 1, "candidate": 1,
  "last_index": 0, "last_term": 0}}
{"type": "status", "id": 1, "role": "candidate", "term": 1,
 "leader": null, "last_index": 0, "commit": 0}
{"type": "reply", "id": "r1", "ok": false, "leader": null}
```

`last_index` and `last_term` describe the end of your log. It is empty until stage 10, so both are 0. In a reply, `ok` false means "ask someone else, or try again".

## How it is tested

The test checks the lines above for clusters of 3 and 5. Then it lets a healthy leader be silent for as long as this network allows, 200 times in a row, and no member may start an election.

For the time without a leader it reads the waiting times your members really use, and plays 2,000 failures with them: one of three members is gone, messages take 1 to 4 ticks, and votes follow the rules you will build in stages 8 and 9. The time counts from the last heartbeat, and no message is lost in these runs, to keep them simple. Python's `random` is given a fixed start, so the same design gives the same result each time.

## Measure it, then break it

Run the tests and compare the result with your prediction. Then try a really different design, not only another number, and run again. The record needs the costs of both.

**Delete.** Remove the randomness altogether: give each member its own fixed wait, and look at both costs. How close together may two waits be on this network?

**Break it.** Lower your shortest wait one tick at a time until the tests catch it. Then make the range narrower and narrower, and watch the time without a leader. Where does it turn, and why does it turn at all?

## How real systems decide

- **Raft's authors** first gave each candidate a rank, so that they would take turns. They found it caused trouble with availability in corner cases, and "concluded that the randomized retry approach is more obvious and understandable" ([the Raft paper](https://raft.github.io/raft.pdf), section 5.2).
- **Redis Cluster** does use ranks, together with chance: a copy waits 500 milliseconds, plus a random time up to 500, plus 1 second for each copy that has newer data than it has ([Redis Cluster specification](https://redis.io/docs/latest/operate/oss_and_stack/reference/cluster-spec/)). The rank goes to the copy with the best data, not to a fixed name.
- **etcd** waits 1,000 milliseconds by default and sends a heartbeat every 100. Its guide asks for at least 10 times the time a message needs to travel there and back, and gives 130 milliseconds as reasonable across the United States ([etcd: tuning](https://etcd.io/docs/v3.5/tuning/)).

## Common mistakes

- Using the real clock. Time exists only as ticks.
- Keeping the same waiting time after an election instead of choosing the next one.
- Starting the count again on every message, also on those of an old term.
- Forgetting `done`, printing it before the results, or not flushing.

## Explain it back

1. What is the longest silence of a healthy leader here, and which three events make it?
2. Your design costs more than the floor. How much of that is waiting, and how much is elections that nobody won?
3. A narrow range starts every election early and still leaves the shop without a leader for longer. Explain that to someone who has not read this page.
4. The three machines move into one room, where a message takes 1 tick and is never lost. What do you change, and what is the new floor?
