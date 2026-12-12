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

1. Choose a file name in DIR, for example `raft.log`. Use the same kind of log you wrote in part 1: records with checksums, appended, flushed and synced with `os.fsync`. You can reuse your file from stage 3 and 4 as it is. A damaged or cut tail must be dropped, as in stage 3, and new records must go after the good part.
2. Two kinds of record are enough. One says "term T, voted for V" (V may be `null`). The other says "entry E is now at index I (replacing any entry there), and any entries after index I are removed", which covers both adding an entry and replacing conflicting ones. When you replay the records in order, you get the term, the vote and the log.
3. On start: create DIR if needed, load the file, set term, vote and log from it, print `{"type": "ready"}`, then work as before. Role is `follower`, `leader` is `null`, `commit` is 0, the store is empty, and the election timer is a fresh random value from 10 to 20.
4. During each input line, collect the records. Before you print anything for that line, append them to the file and sync it. If there is nothing new to save, do not touch the file.
5. When the commit number moves up, apply from the start. After a restart the store must be rebuilt by applying all entries up to the commit number again, in order.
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

## Explain it back

For each of the three things a member saves, say what could go wrong if it was lost in a restart. Why does the order "save, then print" matter more than anything else here?
