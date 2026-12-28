## 1 The situation

A cluster of three members serves clients. The leader's machine stops. Clients now wait, and the cluster must elect a new leader quickly. Say the leader sends a heartbeat every 3 ticks. A follower that hears nothing for too long starts an election. The network is not steady. In the test, three heartbeats in a row are held back by 8 ticks, so for a while no heartbeat arrives at all, and then three arrive together.

Two costs pull against each other. If the waiting time is too short, a healthy leader is replaced for no reason: every election starts a new term, and clients are refused during it. If the waiting time is too long, a real failure takes longer to notice, and clients wait longer. Who needs each limit is answered in section 4.

## 2 The idea

Some words first, because you will use them for eight stages.

A **member** is one copy of the database, one running program. A cluster is three members (or five). Each has a number, its **id**: 1, 2, 3.

Raft chooses one member to be the **leader**. Clients send their changes to the leader. The leader gives them to the others, the **followers**, and answers the client only when enough of them have the change. If the leader dies, the followers choose a new one. For that they need to notice that the leader is gone.

A follower cannot see the leader. All it can know is that it has not heard from it for some time. So every member keeps a clock and, when too much time passes without news from a leader, it stands up and says: "I would like to lead. Vote for me." That is an **election**. An election belongs to a numbered period called a **term**. Terms only go up: term 1, term 2, and so on. Each election starts a new term. Terms let members tell old news from new news.

A member that is asking for votes is a **candidate**. So a member has a **role**: `follower`, `candidate` or `leader`.

Time and the network differ on every run, which makes distributed systems hard to test. So your program gets neither. It has **no clock** and **no network**. Everything arrives on standard input as one line of JSON, and everything it does goes out as lines of JSON. JSON is a plain text format for structured data, and Python reads and writes it with the `json` module. A test (or a helper program) plays the clock and the network. It sends `{"type": "tick"}` to say "one unit of time has passed". That unit is a **tick**. You never ask what time it is. You count ticks, so every run can be repeated exactly.

Run it like this:

```
python main.py node 1 1,2,3 data1
```

`1` is this member's id, `1,2,3` lists all ids in the cluster, and `data1` is a folder for files (used from stage 12; for now just create it).

The program prints `{"type": "ready"}` first. Then, for every input line, it prints zero or more result lines and then `{"type": "done"}`, flushed. `done` tells the test that you have finished with that input line. Here is a real run of member 1 of 3, fed `status` and then ticks:

```
{"type": "status", "id": 1, "role": "follower", "term": 0, "leader": null, "last_index": 0, "commit": 0}
```

Then the member prints nothing until its waiting time runs out. When it does, it asks for votes, one line per member:

```
{"type": "send", "to": 2, "body": {"kind": "vote_request", "term": 1, "candidate": 1, "last_index": 0, "last_term": 0}}
{"type": "send", "to": 3, "body": {"kind": "vote_request", "term": 1, "candidate": 1, "last_index": 0, "last_term": 0}}
```

Nobody answered, so it asks again after another waiting time, with a higher term. A status then shows a candidate, and a client request is refused:

```
{"type": "status", "id": 1, "role": "candidate", "term": 3, "leader": null, "last_index": 0, "commit": 0}
{"type": "reply", "id": "r1", "ok": false, "leader": null}
```

The gaps differ because the waiting time is **random**. If all members waited the same time, they would stand up together and split the votes.

### The material and the floor

The material here is **time**, and the program can only see it as **ticks**. A tick is one unit of time that the test sends. A message arrives at some tick, and a late message arrives later. So the cost of a timeout is measured in ticks of silence.

The floor is the shortest waiting time that can never start an election while a leader is alive, in the scenario of section 4. Work it out before you write any code: list the arrival tick of each heartbeat in section 4, find the longest silence between two arrivals, and add one tick. Write the arithmetic in the `## Floor` part of your decision record. The test prints the floor it computes when you run it (section 5), so you can check yourself.

## 3 The decision

Your waiting time must be random, and it must be a whole number of ticks. Some designs that really work:

- **A wide random window.** Each waiting time is drawn from a wide range, for example from the floor up to 20. Good spread, so two members rarely stand up together. Failover can take nearly the whole range.
- **A narrow random window.** Each waiting time is drawn from a narrow range just above the floor. Failover is quick and predictable. Less spread, so split votes are a little more likely in a real cluster.
- **A timer below the floor.** The member starts an election during the silence of section 4, while the leader is alive. A needless election.
- **A fixed waiting time.** Every member waits the same time, so they would stand up together. No spread.

Each design above is a real choice, and each costs something: failover time, spread, or margin against a longer silence. Choose one, and say in your record what you traded. Note that a window that is too narrow is not wrong in a calm network. It only fails when the network is not calm.

## 4 The limits

The test is `heartbeat_scenario` in `tests/s07.py`. A leader (member 2) sends 40 heartbeats, every 3 ticks. Three of them are held back by the network (see the situation in section 1). The member under test must not start an election while heartbeats arrive, and it must start one within **20 ticks** after the last heartbeat. Both are counted in ticks, so every machine gets the same answer.

The test also checks the rest of the stage: a member with no leader at all starts an election within 20 ticks, its waiting time is random (different values across elections), and each `vote_request` goes to every other member.

### What your program must do

Add the command `node ID IDS DIR` to `main.py`. IDS is a comma list such as `1,2,3` or `1,2,3,4,5`.

1. Print `{"type": "ready"}`, flushed.
2. A member starts as follower, in term 0, with no leader, with an empty log (`last_index` 0, `commit` 0).
3. Each waiting time is a random whole number of ticks, chosen by your window (section 3). It must be the same kind of choice in every election: a new random value after each one.
4. Each tick counts one. When the count reaches the waiting time, an election starts: the term goes up by 1, the member becomes `candidate`, it votes for itself, a new random waiting time begins, and it sends one `vote_request` to every other member.
5. A `vote_request` is the line `{"type": "send", "to": N, "body": {"kind": "vote_request", "term": T, "candidate": MYID, "last_index": 0, "last_term": 0}}`. `T` is the new term. The last two fields describe your log: the number of its last entry and that entry's term. Your log is empty until stage 10, so both are 0 for now. The `to` is the other member's id.
6. If nothing happens, the next election starts after another waiting time, with a new term each time.
7. `{"type": "status"}` prints `{"type": "status", "id": MYID, "role": ..., "term": ..., "leader": null, "last_index": 0, "commit": 0}`.
8. `{"type": "client", "id": ..., ...}` is answered `{"type": "reply", "id": SAMEID, "ok": false, "leader": null}`. `ok` false means "ask someone else or try again".
9. Print `{"type": "done"}` after every input line, also for `message` lines, which you ignore until stage 8.

The solitary checks (the first vote_request, the spread of waiting times, the vote_request to every member in clusters of 3 and 5) are unchanged. Only the lower bound of 10 ticks is gone: the limit is now the one in section 4.

Question the requirement. Who needs the 20-tick limit, and what breaks without it? A client that waits for a new leader. Who needs no election during the silence? The cluster: a needless election changes the term and refuses clients. Which requirement would you drop first if the network were very jittery, and what would you lose? Write that answer in your record under "When I would change my mind".

## 5 Measure it

Run your solution and read the INFO line. It shows the ticks from the last heartbeat to the first election, the limit, the floor and the multiple of the floor:

```
python3 cli/runner.py --course crash-db --stage timeout --solution DIR
```

`DIR` is your solution folder. A run is fully determined by the ticks, so the same design always prints the same line. Write the multiple of the floor in your record, then change your window and run again.

Delete before optimising: is the lower end of your window needed at all once the silence of section 4 is over? Name the part of the design you would remove before you tune the numbers. Break it: how long a silence could your window tolerate before a false election? Work it out from the lower end of your window and the floor, on paper, and write the answer in your record. It is a question, not a test.

## Common mistakes

- Using the real clock. Time only exists as ticks.
- Starting an election before the waiting time has run out.
- Not choosing a new random waiting time after each election.
- Forgetting `done`, or printing it before the results.
- Forgetting to flush.
- Resetting the waiting time only on votes, and not on heartbeats from a leader.

## How real systems decide

Real libraries make the same choice, and their documentation and source show how:

- etcd's Raft library, `raft.go`: the randomized election timeout is `electionTimeout + rand(electionTimeout)`, so it lies in the range from `electionTimeout` to twice that minus one. Source: https://github.com/etcd-io/raft/blob/main/raft.go
- etcd's tuning guide: the election timeout should be at least 10 times the round-trip time, to allow for variance in the network. A higher election timeout takes longer to detect a leader failure. Source: https://etcd.io/docs/v3.5/tuning/
- HashiCorp's Raft library, `config.go`: `HeartbeatTimeout` is the time a follower waits without contact from a leader before it attempts an election, and `ElectionTimeout` is the same wait in the candidate state. Both default to 1000 milliseconds. Source: https://github.com/hashicorp/raft/blob/main/config.go

The etcd window is a fixed design: a base value and a random extra of the same size. Your window is a choice inside the same trade-off.

## Explain it back

Answer in your own words, with the numbers from your runs:

1. Work out the floor for the scenario of section 4. Which heartbeat arrival gives the longest silence, and why?
2. Which of the four designs in section 3 would you pick for a cluster across two data centres with a slow, jittery link? Which for a cluster on one switch?
3. Why does a fixed waiting time fail even when no heartbeat is late?
4. What does a higher election timeout cost during a real leader failure, and what does it save during a jittery network?
