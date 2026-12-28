## 1 The situation

A key-value store on a small device (a sensor, a phone, a cheap server) takes writes all day. In this test 40 keys are updated 300 times, and the log keeps every version. Without help the files only grow, and the device fills up. The requirement is a disk limit: after a long run the files must stay close to the live data. Each compaction costs work: it rewrites every live key and value, and each write costs syncs. So the requirement that matters has a cost on both sides: disk space against rewritten bytes.

## 2 The idea

The new command is `COMPACT`. It rewrites the storage so that old versions take no space:

Here is a real run. A finished version was given 300 changes: `SET key0 ...` to `SET key4 ...`, each key set 60 times with a new value. The log was 15790 bytes. After `COMPACT`, the same folder held one file of 265 bytes, with five records, one for each live key:

```
> COMPACT
OK
> GET key4
VALUE value number 299 written again
> COMPACT
OK
```

(The second `COMPACT` in a row is fine and gives `OK` again.) The new log is what you would get by replaying the old one, then writing out only the result.

(The second `COMPACT` in a row is fine and gives `OK` again.) The new log is what you would get by replaying the old one, then writing out only the result.

Now the danger. The simplest plan is: empty the log, write the live data into it. Think about what happens if the power goes out in the middle. The old records are gone, and the new ones are half written. You have lost data that the database promised to keep. This is the same trap as before, in a new place. Never destroy the only good copy until a complete new copy is safe.

The standard way is: write a **new file** next to the old one, make sure it is complete and on the disk, and then swap it in with one step. Python has that step: `os.replace(new, old)` renames the new file over the old one. On POSIX systems such as Linux, a successful rename of this kind is **atomic**: the name `wal.log` points to either the whole old file or the whole new one, never a mixture. Python's documentation makes this promise only for POSIX, so a Windows run may not give it. Think about each moment of the swap:

- A crash before the swap leaves a complete old `wal.log`, and a leftover new file that may be half written.
- A crash after the swap leaves the new `wal.log`.

Nothing is lost in either case. The leftover new file is harmless if your program ignores it or deletes it when it starts. Do delete it: a stray file counts towards the size limit below.

Also, on Linux you can make the rename safe with a sync of the folder as well. The test does not cover that gap, and neither can you from Python on Windows; see "How it is tested".

### The material and the floor

Two things are counted in this stage: **bytes on disk** (the size of every file in DIR) and **bytes rewritten** (the live keys and values that COMPACT writes again). Each compaction also costs syncs.

The floor is the least number of compactions the workload could need, computed from the material. Work it out before you write any code: the total number of key and value characters written in the run, and the room a compaction gives you (the size limit minus the live data). Write the arithmetic in the `## Floor` part of your decision record. The test prints the floor it uses when you run it (section 5), so you can check yourself.

## 3 The decision

The test is run without any `COMPACT` command. Your program must compact on its own. When? Some designs that really work:

- **At a small multiple of the live data.** Compact when the log is a small multiple of the live data, for example 2 times or 3 times. The disk stays near the live size, and the compactions are frequent.
- **At a larger multiple.** Compact when the log is a larger multiple, for example 4 times. Fewer compactions, and the disk may grow further before each one.
- **Never on its own.** Only the explicit `COMPACT` command ever compacts. Cheapest in writes, but the disk fills up in a long run.

Each rule is correct: the data is the same whichever one you pick. The question is which cost you can pay on this device. Keep your choice, and the reason, in your record.

Stages 3 and 4 still hold: a small log must only grow, so your rule must leave a small log alone. A rule that compacts too early breaks them.

Explicit `COMPACT` stays in the command set. Your automatic rule may use the same code.

## 4 The limits

The test is `auto_compact` in `tests/s06.py`. It sends 300 SETs on 40 keys, with no COMPACT command, and then checks the directory. Two counted limits:

- **The files in DIR at the end must be at most 4 times the live keys and values, plus 4096 bytes.** A rule that never compacts fails this.
- **The program may compact on its own at most 6 times** in the run.

Question the requirement. Who needs the disk limit, and what breaks without it? Who needs the compaction limit, and what breaks without it? If the device had a slow flash memory where each rewrite wears it out, which of the two limits would you tighten first? Write your answer in your record under "When I would change my mind".

The explicit COMPACT tests are unchanged in what they check: COMPACT answers OK, the data is the same, and writes after it survive a restart. It must still shrink the files when there is something to shrink.

### What your program must do

Add `COMPACT` to the commands.

1. `COMPACT` answers `OK` once the new storage is in place. Inside a transaction it answers `ERR` and changes nothing.
2. Afterwards, all files in DIR together are at most 4 times the live keys and values plus 4096 bytes. "Live keys and values" means the total number of characters in all keys that exist now plus all their values.
3. A crash or a power cut at any step of COMPACT loses nothing. Leftover files do no harm.
4. After COMPACT, writing still works: `SET`, `DEL`, transactions, and a restart all behave as before. The records you write after it go to the end of the new `wal.log`.
5. `wal.log` may shrink only here (and when you cut a damaged tail, from stage 3). Other files in DIR are allowed from this stage on.
6. On start, a leftover temporary file from an unfinished COMPACT is removed before anything else is done.
7. Your automatic rule (section 3) runs without any COMPACT command, and must meet the limits in this section.

## 5 Measure it

Run your solution and read the two INFO lines. Each shows the value, its limit, the floor and the multiple of the floor:

```
python3 cli/runner.py --course crash-db --stage compact --solution DIR
```

`DIR` is your solution folder. The first line is the bytes left on disk; its floor is the live data. The second is the compactions your program did on its own; its floor is the one you computed. Write both multiples in your record. Then change your rule and run again.

Delete before optimising: is the explicit COMPACT command needed once the rule compacts on its own? Name what you would remove from the rewrite (for example a copy of data that does not change) before you think about making it faster. Break it: at what ratio of live to total writes would your rule fail the disk limit or the compaction limit? Work it out on paper and write the answer in your record. It is a question, not a test.

## How it is tested

The test writes many versions of some keys, then runs `COMPACT` and adds up the sizes of every file in DIR. It checks the limit, then asks for every key and checks the values. It stops your program at each disk step of COMPACT, and cuts files back to their last synced size, as in stage 4, and checks that the data is the same after the restart. It checks that writes after a restart and after a compaction survive. It does not damage `wal.log` in runs that used COMPACT.

The test cannot cover one thing, and neither can you from Python on Windows. After a rename, the new **name** is stored in the folder, and the folder's bytes could in principle be lost in a real power cut even if the file's content was synced. On Linux one syncs the folder too. Here, that is a known gap, and the test acts out the power cut, it does not cut real power.

## Common mistakes

- Writing the new data into the old file. The old copy is gone before the new one is safe.
- Forgetting to sync the new file before the swap. A power cut then leaves a new `wal.log` that is empty or short.
- Calling `os.replace` while the old log is still open. On Windows it fails.
- Not reopening the log after the swap, so later writes go to a closed or deleted file.
- Leaving the new temporary file around, so the size limit is missed after a crash.
- Running COMPACT inside a transaction. It must answer `ERR`, and the open transaction stays open.

## How real systems decide

Two real designs, both read in their documentation:

- SQLite's WAL mode, at https://www.sqlite.org/wal.html: by default an automatic checkpoint runs when the WAL file reaches 1000 pages. A checkpoint copies content from the WAL file back into the database file. The checkpoint does not normally shrink the WAL file; it lets SQLite start writing over it from the beginning. That is the threshold design of section 3, and it keeps the WAL size near the threshold instead of shrinking it each time.
- Python's `os.replace`, at https://docs.python.org/3/library/os.html#os.replace: the page says that a successful rename is atomic only where the platform guarantees it, which is POSIX systems. That is the swap of section 2.

Because SQLite's checkpoint does not shrink the file, its disk use is set by the threshold, not by the live size. Your rule is the same kind of decision: a threshold, measured against a disk limit and a count of rewrites.

## Explain it back

Answer in your own words, with the numbers from your runs:

1. Work out the floor for the test run. Why can no rule reach a floor of compactions and also keep the disk at the live size?
2. Which of the three designs in section 3 would you choose for a device whose writes are cheap but whose storage is tiny? Which for the reverse?
3. Why must the new file be complete and synced before the swap? What does the old file give you if the power fails after the swap?
4. Name a real traffic pattern (a burst of updates to one key, many keys updated once, a long idle time) that would change which rule is best, and say in which direction.
