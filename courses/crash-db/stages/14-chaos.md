## What you are building

Nothing new to write here. The test now tries to break your cluster with everything at once: lost, late, repeated and reordered messages, members cut off from the others, kills and power cuts. You pass if the cluster behaves correctly through all of it. Then you run it live and look back at what you built.

## The idea

Most bugs in a system like this need an unlucky order of events: a late message, a leader that dies just after it commits, a restart between a save and a reply. Each rule from stages 7 to 13 closes one such gap. This stage looks for the gaps that remain.

The test checks three things.

1. **No confirmed write is lost.** If a client was told `ok` true, the change stays, whatever fails later, as long as a majority of members come back.
2. **Every answer fits one single order that respects real time.** This is called **linearizable**. Picture all requests on one line, as at a shop with one cashier. Answers must be what one careful machine would give if it handled the requests in that order. If A was answered before B was sent, A comes first. So a GET that starts after a SET was confirmed must show that value or a later one, and never an older value after a newer one was seen.
3. **The cluster works again once the trouble ends.**

Clusters of 3 and 5 are tested. A cluster of 3 survives 1 dead member and a cluster of 5 survives 2. With more down, no majority exists, nothing commits and requests get no answer. That is correct.

If a test fails, read its message and ask which earlier rule broke. Usual suspects: a vote or term not saved before use (stage 12); an old-term entry committed by counting copies, or a follower committing past what the leader proved (11); a stale reply from an older term that moved `match` or counted as a vote (9, 10); a leader that does not step down at a higher term (8); a repeat that took effect twice (13).

## Your task

Make the stage test pass. After every fix, run all earlier stages again.

Then do the live demonstration. In the folder with `main.py` and `cluster.py`, run `python cluster.py`. It starts three of your members as separate programs and passes their messages along. Here is a real run. Lines with `>` were typed. Member numbers and terms will differ in yours:

```
> set city Lisbon
  OK   (answered by member 2)
> add visits 1
  1   (answered by member 2)
> add visits 1
  2   (answered by member 2)
> status
  member 1: follower, term 1, entries 3, committed 3
  member 3: follower, term 1, entries 3, committed 3
  member 2: leader, term 1, entries 3, committed 3
> kill 1
  members running: [2, 3]
> status
  member 2: leader, term 1, entries 3, committed 3
  member 3: follower, term 1, entries 3, committed 3
> get city
  Lisbon   (answered by member 2)
> add visits 1
  3   (answered by member 2)
> set city Porto
  OK   (answered by member 2)
> kill 2
  members running: [3]
> set city Faro
  No answer. Is a majority of the members running?
> start 1
  members running: [1, 3]
> get city
  Porto   (answered by member 3)
> add visits 1
  4   (answered by member 3)
> status
  member 3: leader, term 22, entries 8, committed 8
  member 1: follower, term 22, entries 8, committed 8
```

The write `set city Faro` got no answer: one member of three cannot make a majority. A write with no answer may or may not have happened; here it did not. When member 1 returned, member 3 became leader and no confirmed write was lost.

Try it yourself: kill the leader, write, bring it back, write again. Then kill all three, start two, and read. In another real run, after that, `get city` still answered Lisbon and `add visits 1` answered 2. That is the saved log doing its job.

### What you built

- Part 1: a one-machine key-value store with a write-ahead log, checksums, `fsync` before `OK`, atomic transactions and safe compaction.
- Part 2: a cluster of 3 or 5 members on Raft: elections, log replication, a commit rule, saved state, and requests that take effect once.

The two parts are separate programs. `node` keeps its own small key-value data, built from the replicated log; it does not use the part 1 store.

### What it does not do

- The Raft log is never shrunk (no snapshots), so it and the start-up time only grow.
- Members cannot be added or removed.
- There is no real network, only lines that a test or `cluster.py` carries.
- A new file's name can be lost in a real power cut, because Python on Windows cannot sync a folder.
- The tests act out power cuts and network faults. A disk that lies about `fsync` is not covered.
- A changed byte in the middle of a log drops everything after it. A real database may refuse to start and ask for help.
- It is slow by design: a sync on every change, and reads go through the log.

### How to describe it truthfully

Say what you built, what it was checked against, and where the limits are:

"Built a crash-safe key-value store in Python with a write-ahead log, checksums, fsync and atomic transactions, then a three-member replicated version using the Raft algorithm (leader election, log replication, commit rule, persistence, exactly-once requests). Checked with simulated crashes, power cuts and network faults, including a linearizability check. No snapshots, no membership change, no real network."

Do not call it production-ready, proven correct, or safe against real power failures. Say what the tests did. A short, exact claim is trusted more than a large one.

## How it is tested

The test runs many scenarios on clusters of 3 and 5. It loses, delays, repeats and reorders messages, splits the cluster into groups that cannot talk, kills members, and acts out power cuts by cutting files to their last synced size (stage 4). It records every request and answer and checks the three properties above.

**This is an act.** No real power is cut and no real network is broken.

## Common mistakes

- Fixing one failing scenario and not its cause. The cause fails again in another order of events.
- Treating "no answer with a dead majority" as a bug.
- Adding sleeps or real clocks. The program must stay driven by ticks.

## Explain it back

In your own words, what did you build, and what does it not do? Write the paragraph you would put in a portfolio, using only claims that you can show. Then check each claim against the list above: which test or which run shows it?

## Going further

You are done with the tested part. The ideas below are not tested. Each one is a real limit of this project, and a good answer when someone asks "what would you do next?" Pick one, find out where you could run it, and write down what you measured.

**A real network.** Your members already run as separate programs, but their messages travel as lines through the test harness or `cluster.py`. Give them real sockets instead, put them on separate machines, and kill and restart them at random. This is what [Jepsen](https://jepsen.io) does to real databases; read one of its reports, for example on etcd, to see how bugs are found. Judge the results with a linearizability checker such as [Porcupine](https://github.com/anishathalye/porcupine), the same idea the stage 14 test uses.

**Real power cuts.** The tests pretend that a crash loses everything not synced. A real disk can also reorder writes or tear a sector. Tools such as [ALICE](https://github.com/madthanu/alice) record the writes a program makes and try every order a crash could leave behind. On Linux, `dm-log-writes` does something similar.

**Snapshots for followers that fall far behind.** Your log keeps growing on the followers. Raft's InstallSnapshot message (section 7 of the paper) lets a leader send its compacted state instead.

**Compare with real systems.** Measure your write speed against [etcd](https://github.com/etcd-io/etcd), which uses Raft, on the same machine. Expect to be slower: the interesting part is explaining by how much, and where the time goes.

**Where to run a cluster for free.** Three processes on your laptop are enough to start. For separate machines, try WSL2 next to Windows, three containers with Docker, or the free tier of a cloud provider. Check the current terms before you sign up.
