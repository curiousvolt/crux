## What you are building

Part 1 gave you a database that survives a crash on one machine. But one machine has a weak point: the machine itself. If its disk dies or it catches fire, the data is gone, and while it is down nobody can use the database. Part 2 fixes that with **three copies**, each on its own machine, that keep the same data and keep working when one of them dies.

The hard part is making the copies agree. If two copies accept different changes at the same time, they drift apart. The method you will build is called **Raft**. This stage is the first small piece: a copy that notices nobody is in charge and asks to be.

`python main.py serve DIR` from part 1 stays as it is. You add a new command, `node`, next to it.

## The idea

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

Then 40 ticks, one line each. Nothing was printed for ticks 1 to 11. At tick 12 it printed:

```
{"type": "send", "to": 2, "body": {"kind": "vote_request", "term": 1, "candidate": 1, "last_index": 0, "last_term": 0}}
{"type": "send", "to": 3, "body": {"kind": "vote_request", "term": 1, "candidate": 1, "last_index": 0, "last_term": 0}}
```

Nobody answered, so it asked again at tick 22 with `"term": 2` and at tick 37 with `"term": 3`. A status then showed a candidate in term 3, and a client request was refused:

```
{"type": "status", "id": 1, "role": "candidate", "term": 3, "leader": null, "last_index": 0, "commit": 0}
{"type": "reply", "id": "r1", "ok": false, "leader": null}
```

The gaps differ because the waiting time is **random**. If all members waited the same time, they would stand up together and split the votes.

## Your task

Add the command `node ID IDS DIR` to `main.py`. IDS is a comma list such as `1,2,3` or `1,2,3,4,5`.

1. Print `{"type": "ready"}`, flushed.
2. Start as follower, term 0, no leader, with an empty log (`last_index` 0, `commit` 0).
3. Pick a random whole number from 10 to 20 (`random.randint(10, 20)`). This is the **election timeout**, in ticks.
4. On `{"type": "tick"}`: count one tick. When the count reaches the timeout, start an election: add 1 to the term, become `candidate`, vote for yourself, pick a new random timeout and restart the count, and send one `vote_request` to every other member.
5. A `vote_request` is the line `{"type": "send", "to": N, "body": {"kind": "vote_request", "term": T, "candidate": MYID, "last_index": 0, "last_term": 0}}`. `T` is the new term. The last two fields describe your log: the number of your last entry and its term. Your log is empty until stage 10, so both are 0 for now; from stage 10 on, fill in the real values. The `to` is the other member's id.
6. If nothing happens, the next election starts after another timeout, with a new term each time.
7. `{"type": "status"}` prints `{"type": "status", "id": MYID, "role": ..., "term": ..., "leader": null, "last_index": 0, "commit": 0}`.
8. `{"type": "client", "id": ..., ...}` is answered `{"type": "reply", "id": SAMEID, "ok": false, "leader": null}`. `ok` false means "ask someone else or try again".
9. Print `{"type": "done"}` after every input line, also for `message` lines, which you ignore until stage 8.

## How it is tested

The test starts your program as a single member, sends ticks one line at a time and watches for `vote_request` lines. It checks that the first one comes after 10 to 20 ticks, that the term goes up with each election, and that every other member is asked. It tries clusters of 3 and 5. It also checks `status` and the refusal of client requests.

## Common mistakes

- Using the real clock. Time only exists as ticks.
- Starting the election outside 10 to 20 ticks.
- Not choosing a new random timeout after each election.
- Forgetting `done`, or printing it before the results.
- Forgetting to flush.

## Explain it back

Why do the members wait for random times instead of all the same time? And why is it useful that the program has no clock of its own?
