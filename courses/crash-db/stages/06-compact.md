## The situation

A controller in a factory keeps the latest reading of every sensor in your database. Updates never stop, and your log keeps every old version. Two parts of the machine set the limits.

**The disk.** The latest readings are 200 MB. The database gets 1 GB. When that is full, the controller stops, and so does the line it controls. So the files may be at most **5 times** the live data.

**The flash chip.** Flash wears out: each cell can be erased and written only so many times. This controller has a 4 GB chip that is good for 3,000 rounds, which is 12,000 GB in total. The machine must run for 10 years. That leaves about 3.3 GB a day. The sensors send 1.3 GB of records a day, so for every byte they send, your program may write at most **2.5 bytes**.

## The idea

Throwing old versions away is called **compaction**: write a new file that holds one record for each live key, then put it in place of the log.

That frees space, but it is not free. Every compaction writes all the live data again, also the part that did not change. Compact often, and the disk stays small while the flash wears out. Compact rarely, and it is the other way round.

One detail matters for the disk. During a compaction the old log and the new file exist at the same time. The largest moment is not before the compaction but in the middle of it.

## The decision

When should your program compact, without being told? These rules all work:

- **When the log has grown by a factor.** Remember the log's size after the last compaction and compact when it is some number of times larger. One number to store.
- **When enough of the log is dead.** Keep count of the bytes that belong to old versions and compact when they are a certain share of the file. More bookkeeping, and it does not compact a log that grew only because new keys were added.

Then there is the number itself: a low one spends flash, a high one spends disk.

**Shortcuts that fail:** never compacting; compacting whenever the file passes a fixed size; and comparing the log with the keys and values alone, forgetting what a record adds around them.

## The floor

Two materials, two floors:

- **Disk.** Without compressing, the files cannot be smaller than one record for each live key.
- **Flash.** Every change must reach the disk once, so the program cannot write less than one record for each `SET`.

The test sends 600 `SET`s to 40 keys, then 3,200 `SET`s to 400 keys with tiny values. Find the size of one of your records (write ten and look at the file), and work out both floors for both runs. Then predict: if you compact when the log is 3 times the live data, how large is the disk at its largest moment, and how many bytes are written for each byte sent?

Write the floors and your prediction in the record before you run the tests.

## The limits

| Cost | Limit | Who needs it |
|---|---|---|
| Disk at its largest moment | 5 times the live records, plus 8 KB | the controller, which stops when the disk is full |
| Bytes written | 2.5 times the records sent | the flash chip, which has to last 10 years |

The extra 8 KB lets you leave a small log alone. Stages 2 and 3 need that: a small log may only grow.

**Question the requirement.** One of these two limits comes from the word "10". Which one, and what would you do with your rule if the machine only had to last 3 years?

## Your task

Add the command `COMPACT`, and your own rule that runs the same code without being asked.

1. `COMPACT` answers `OK` once the new storage is in place. Inside a transaction it answers `ERR` and changes nothing. A second `COMPACT` right after the first is fine.
2. After it, all files in DIR together are at most 4 times the live keys and values plus 4096 bytes. (The test uses values of 20 characters or more for this check.)
3. A crash or a power cut at any step loses nothing. Never destroy the only good copy: write the new file, sync it, and only then swap it in with `os.replace(new, old)`.
4. After it, `SET`, `DEL`, transactions and restarts work as before, and new records go to the end of the new `wal.log`.
5. `wal.log` may shrink only here, and when you cut off a damaged tail (stage 3).
6. When the program starts, it deletes a file left over from an unfinished compaction.

Here is a real run. A log of 300 changes to 5 keys was 15,790 bytes long:

```
> COMPACT
OK
> GET key4
VALUE value number 299 written again
```

Afterwards the folder held one file of 265 bytes with five records.

## How it is tested

The test runs `COMPACT` on many versions of 40 keys, checks the size and every value, and restarts the program. It stops your program at each disk step of `COMPACT`, with and without a power cut, and checks that nothing is lost. Then it sends the two long runs, adds up what your program wrote at each sync, and notes the largest size of the folder.

One gap: after a rename, the new name is stored in the folder, and that could be lost in a real power cut. On Linux you sync the folder as well. Python cannot do that on Windows, so the test does not cover it.

## Measure it, then break it

Run the tests. Under the result you see each cost, its limit, its floor, and how many times the floor you paid. Compare them with your prediction.

Now change the rule, not only its number, and run again. The record needs the costs of two designs.

**Delete.** Your compaction writes every live record. Think of a store in which nine keys out of ten never change. Which of those bytes would you like not to write again, and what would you have to split to manage it?

**Break it.** The second run has ten times the keys and tiny values. Look at which of your four numbers moved most between the runs, and explain why. Then find the run of `SET`s that makes your rule write the most for each byte sent. Can it ever pass 2.5? Show why, or why not.

## How real systems decide

- **Redis** compares the log with its size after the latest rewrite, and rewrites it when it has grown by 100 percent, but never below 64 MB ([redis.conf](https://raw.githubusercontent.com/redis/redis/unstable/redis.conf), `auto-aof-rewrite-percentage`).
- **Bitcask**, the storage of Riak, goes by dead data: by default a file asks for a merge when 60 percent of its keys are dead, or when dead keys fill 512 MB ([Riak: Bitcask](https://docs.riak.com/riak/kv/2.0.4/setup/planning/backend/bitcask/)).
- **SQLite** in WAL mode does something else. It copies the changes back into the database file when the log reaches 1,000 pages, and then writes over the log from the start instead of shrinking it ([SQLite: WAL](https://www.sqlite.org/wal.html)).
- The 3,000 rounds are the low end of what Raspberry Pi gives for MLC flash. The cheaper TLC flash gets 1,000 to 3,000 ([Raspberry Pi white paper](https://pip-assets.raspberrypi.com/categories/1261-transitioning/documents/RP-010155-WP-1-Transitioning%20from%20MLC%20to%20TLC%20flash%20memory%20on%20Raspberry%20Pi%20Compute%20Modules.pdf)).

## Common mistakes

- Writing the new data into the old file. The old copy is gone before the new one is safe.
- Swapping before the new file is synced. A power cut then leaves a short or empty `wal.log`.
- Calling `os.replace` while the old log is still open. On Windows it fails.
- Not opening the log again after the swap, so later writes go to a file that is no longer there.
- Leaving the new file behind after a crash.

## Explain it back

1. How many times the floor did each of your two designs cost, for disk and for flash? Where do the extra bytes come from?
2. Two compactions in a row cost almost nothing with 40 keys and a lot with 400. Why?
3. A phone has plenty of storage and cheap flash. Which way do you move your number, and which limit do you meet first?
4. What must be true on the disk just before the swap, and what would you find after a power cut on each side of it?
