## What you are building

So far a member that stops is gone for good, with everything it knew. In a real cluster a member is killed, or the machine loses power, and it must come back and carry on without breaking the promises it made before. In this stage you save the few facts a member must never forget, and you load them when it starts.

Stages 7 to 11 stay as they are.

## The idea

What must a member remember? Ask what would go wrong if it forgot.

**The term.** Terms only go up. A member that forgot its term would accept old messages it had rightly refused.

**Whom it voted for in the current term.** Suppose member 2 votes for candidate 1 in term 5, then restarts and forgets. It could vote for candidate 3 in term 5 as well, and both could win. This is the double-vote problem of stage 8, back through a restart.

**The log.** When a follower answers `"ok": true, "match": 7`, it promises: "I have entries up to 7." A leader may count that promise toward a majority and tell a client the change is safe. If the follower then restarts with an empty log, the promise was false, and the change may now exist on too few members.

Three things, then: **the term, the vote and the log entries**, the **persistent state**. Everything else can be rebuilt. The commit number is not saved: it starts at 0 after a restart and the member learns it again from the leader. The store is rebuilt by applying entries as the commit number grows.

And now the most important rule: the state must be **written and synced before any output that depends on it**. Look at where the dependence lies:

- A vote is saved before the `vote_reply` that says yes. And before the `vote_request` of a new election, which contains a new term and a vote for yourself.
- Log entries are saved before the `append_reply` with `ok` true, and before the leader sends them on.
- A new term is saved before anything is sent in that term.

A simple way to be sure: for each input line, first do all the work in memory and **collect** what must be saved. Then write it, and sync it. Only then print the results. This also means one sync for each input line, however many changes it made.

Here is a real run. A follower of a three-member cluster had committed five entries. Then it was killed and started again on the same folder:

```
{"type": "status", "id": 2, "role": "follower", "term": 1, "leader": 1, "last_index": 5, "commit": 5}
```

That was before the kill. After starting it again, the first status:

```
{"type": "status", "id": 2, "role": "follower", "term": 1, "leader": null, "last_index": 5, "commit": 0}
```

Term and log are back. The leader is unknown and the commit is 0. After the next heartbeat from the leader, three ticks later at most:

```
{"type": "status", "id": 2, "role": "follower", "term": 1, "leader": 1, "last_index": 5, "commit": 5}
```

## Your task

Make the state survive a kill and a power cut. The folder DIR is the third argument of `node`. Each member has its own folder.

1. Choose a file in DIR, for example `raft.log`. Use the same kind of log you wrote in parts of stages 3 and 4: records with checksums, appended, flushed and synced. A damaged or cut tail must be dropped, as in stage 3, and new records must go after the good part.
2. The records must be enough to rebuild three things: the term, the vote (which may be nothing), and the log. A record can say that the term and vote changed, and another can say that an entry is now at some index, replacing any entry there and removing all entries after it.
3. On start: create DIR if needed, load the file, and set the term, the vote and the log from it. Then print `{"type": "ready"}` and work as before. The role is `follower`, `leader` is `null`, `commit` is 0, the store is empty, and the waiting time is a fresh random value from 10 to 20.
4. During each input line, collect the changes. Before anything is printed for that line, they are appended to the file and synced. If nothing changed, the file is not touched.
5. When `commit` moves up, the entries are applied as in stage 11. After a restart the store must be rebuilt by applying all entries up to the commit number again, in order.
6. Everything from stages 7 to 11 stays true.

The Raft log is never shrunk here. The file grows with every entry. Real Raft uses snapshots; this course does not.

## How it is tested

The test runs a member or a cluster, kills a member at some moment, or kills it and cuts every file in DIR back to its last synced size (as in stage 4), restarts it on the same folder, and checks that the cluster goes on correctly. It checks that a restarted member keeps its term, does not vote twice in a term, keeps the entries it confirmed, and starts with commit 0 and learns the new commit. It repeats this at many different moments.

This is an act, not a real power cut. As in stage 4, the loss of a file name after creation cannot be prevented from Python on Windows, so the test does not cover it.

## Common mistakes

- Saving after printing. A kill between the two breaks a promise.
- Forgetting to save the vote, which is the double-vote bug.
- Saving entries but not the removal of conflicting ones. After the restart, old entries return.
- Not syncing. Anything unsynced is lost in the test's power cut.
- Applying only new entries after a restart. Rebuild from index 1.

## How real systems do it

Raft requires the term, the vote and the log to be on stable storage before a node answers, and real implementations do exactly this with one sync per batch of work. The cost is that each sync waits for the disk, so many systems batch messages that arrive close together. Real logs also grow forever unless snapshots are taken, which this course leaves out. The trade-off is durability against write latency, and the rule that stops the promise from being broken is to sync before you speak.

## Explain it back

For each of the three things a member saves, say what could go wrong if it was lost in a restart. Why does the order "save, then print" matter more than anything else here? Why does a real system batch several syncs into one, and what would a batch risk if it printed before syncing?
