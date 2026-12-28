## What you are building

In stage 2 you survived the program being killed. That is not the same as the power going out. In this stage you make sure that a change is on the disk itself, not only in the operating system's memory, before you say `OK`. After it, a write you confirmed survives a power cut.

You will not need to change much code. You will need to understand why this one small call matters.

## The idea

Here is the failure. Your program writes a record, flushes it, and answers `OK`. One second later the power goes out. When the machine starts again, the file is empty. Your database lied again, even though it did everything stage 2 asked.

Why? Because there are layers between your program and the disk:

1. Your program has a buffer. `flush()` moves bytes out of it.
2. The operating system receives them and keeps them in its own memory, called the **page cache**. It writes them to the disk later, when it suits it. The reason is speed: disks are slow, memory is fast.
3. The disk itself may also keep a small cache before the bytes reach the real storage.

After `flush()` your bytes are in layer 2. If your program is killed, the operating system is still running and will finish the job, so stage 2 was safe. If the power fails, layer 2 is gone.

The call that pushes the bytes down is `os.fsync(fd)`. It asks the operating system to write the file to the disk and not to return until that is done. On Windows, Python uses the system call `_commit` for it. The right order is two calls:

```
file.flush()                  # from your program to the operating system
os.fsync(file.fileno())       # from the operating system to the disk
```

`fileno()` gives the number that the operating system uses for the open file, and `fsync` takes that number. Only after `fsync` returns may you answer `OK`.

This is much slower than a plain write, because it waits for the disk. That cost is real, and it is the reason many programs skip it. A database that promises durability cannot skip it. Real databases lower the cost by syncing once for several changes together. You will see that idea again in stage 5.

## Your task

Make every write to `wal.log` reach the disk before `OK`.

1. After a record is written and flushed, the log file is synced with `os.fsync` before the answer is printed.
2. Any other change to a log file that must survive also gets a sync, for example when a damaged tail is cut off in stage 3.
3. Reads (`GET`) and bad commands do not touch the disk, so they do not sync.
4. Everything from stages 1 to 3 must keep working: replay, `ERR` for bad lines, checksums, the cut of damaged tails.

To act out a power cut, the test needs a rule for what is lost. The rule is exact: **a power cut removes everything in a file after its last synced size.** If you synced a file when it was 500 bytes long and then added 100 more bytes without syncing, a power cut leaves 500 bytes. If a file was never synced, a power cut leaves it empty.

Keep your sync in one place, in the same small function that appends a record. Then you cannot forget it on one path.

## How it is tested

The test starts your program with a helper that notes every call to `os.fsync` and the size of the file at that moment. It sends changes. After some `OK` it kills your program and cuts each file in the folder back to the size it had at its last synced moment, or to zero if it was never synced. This is its picture of a power cut. It then starts your program again and checks that every confirmed change is there.

**This is an act, not a real power cut.** No real power is cut. The test cannot know what a real disk does with a cache of its own. It can only check that you asked the operating system to write before you answered.

Then it compares your speed with a real database. [SQLite](https://www.sqlite.org/) is the most widely deployed database there is. The test runs it in its safest setting, WAL mode with `synchronous=FULL` (see [PRAGMA synchronous](https://www.sqlite.org/pragma.html#pragma_synchronous)), which makes the same promise as this stage: every change is synced before the answer. It sits behind the same `SET`, `GET` and `DEL` lines as your program, in Python, on the same disk. The test sends 300 `SET`s to each, one at a time, waiting for each `OK`, in 3 rounds that alternate who goes first. Your median rate must be at least 0.6 times SQLite's. On the machine the course was built on, the reference solution measured 0.76 to 0.84 times SQLite (about 1,200 writes per second against 1,500). A solution that synced twice per write measured 0.49 to 0.51 and fails: the sync is almost all of the cost, so one per change is the budget.

One thing it does not cover, and you cannot cover from Python on Windows: when a new file is created or renamed, the file's **name** lives in its folder, and the folder has its own bytes that also need to reach the disk. On Linux you can open the folder and call `fsync` on it. On Windows, Python cannot. So after a real power cut a new file could lose its name even though its content was synced. Real databases take care of this. In this course it is a known gap.

## Common mistakes

- Calling `fsync` without `flush` first. The bytes may still be in your own buffer, so `fsync` has nothing to write.
- Calling `flush` but not `fsync`. Stage 2 passes, stage 4 fails.
- Syncing after printing `OK`. The order is write, flush, sync, then answer.
- Syncing one file and writing to another. Every file whose content must survive needs its own sync.
- Forgetting to sync after you cut a damaged tail off the log.

## How real systems do it

SQLite in WAL mode with `synchronous=FULL` syncs the WAL file after every transaction commit, and its documentation says that this setting is ACID in WAL mode. The lower settings sync less often and accept that the last transactions may be lost in a power cut. Databases also share one sync between commits that arrive close together, which is called group commit. The trade-off is always the same: each sync costs time, and skipping it risks the promise made to the user.

## Explain it back

Name the three layers between your program and the disk. Which one does `flush()` reach, and which does `os.fsync` reach? Why was stage 2 enough for a killed program but not for a power cut? What does SQLite's `synchronous=FULL` pay for, and what would a lower setting risk?
