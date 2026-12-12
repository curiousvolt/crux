## What you are building

Your log only grows. Set one key a million times and the log holds a million records, though the database knows one value. In this stage you add the command `COMPACT`, which rewrites the storage so that old versions take no space. The hard part is not the rewriting. The hard part is doing it so that a crash or a power cut at any moment loses nothing.

All earlier stages stay true, including sync before `OK`, checksums, and transactions.

## The idea

First, the size problem. Here is a real run. A finished version was given 300 changes: `SET key0 ...` to `SET key4 ...`, each key set 60 times with a new value. The log was 15790 bytes. After `COMPACT`, the same folder held one file of 265 bytes, with five records, one for each live key:

```
> COMPACT
OK
> GET key4
VALUE value number 299 written again
> COMPACT
OK
```

(The second `COMPACT` in a row is fine and gives `OK` again.) The new log is what you would get by replaying the old one, then writing out only the result.

Now the danger. The simplest plan is: empty the log, write the live data into it. Think about what happens if the power goes out in the middle. The old records are gone, and the new ones are half written. You have lost data that the database promised to keep. This is the same trap as before, in a new place. Never destroy the only good copy until a complete new copy is safe.

The standard way is: write a **new file** next to the old one, make sure it is complete and on the disk, and then swap it in with one step. Python has that step: `os.replace(new, old)` renames the new file over the old one, and a rename of this kind is **atomic**. If a crash comes at any moment, the name `wal.log` points to either the whole old file or the whole new one, never a mixture. The steps:

1. Write all live data to `DIR/wal.new`, using the same record format as the log, and sync it.
2. Close both files. (On Windows, `os.replace` cannot replace a file that you still hold open.)
3. `os.replace(wal.new, wal.log)`.
4. Open the new `wal.log` for appending again, and go on.

Check each moment. A crash before step 3 leaves a complete old `wal.log`, and a leftover `wal.new` that may be half written. A crash after step 3 leaves the new `wal.log`. Nothing is lost in either case. The leftover `wal.new` is harmless if your program ignores it or deletes it when it starts. Do delete it: a stray file counts towards the size limit below.

Real databases use the same idea. A key-value store called Bitcask, for example, merges old data files into new ones and drops the dead versions.

## Your task

Add `COMPACT` to the commands.

1. `COMPACT` answers `OK` after the new storage is in place. Inside a transaction it answers `ERR` and changes nothing.
2. Afterwards, all files in DIR together are at most **4 times the live keys and values plus 4096 bytes**. "Live keys and values" means the total number of characters in all keys that exist now plus all their values. The test uses values of 20 characters or more, so a record's own overhead fits in the 4 times.
3. A crash or a power cut at any step of COMPACT loses nothing. Leftover files do no harm.
4. After COMPACT, writing still works: `SET`, `DEL`, transactions, and a restart all behave as before. The records you write after it go on the end of the new `wal.log`.
5. `wal.log` may shrink only here (and when you cut a damaged tail, from stage 3). Other files in DIR are allowed from this stage on.
6. On start, remove any leftover temporary file from an unfinished COMPACT before you do anything else.

## How it is tested

The test writes many versions of some keys, then runs `COMPACT` and adds up the sizes of every file in DIR. It checks the limit, then asks for every key and checks the values. It stops your program at each disk step of COMPACT, and cuts files back to their last synced size, as in stage 4, and checks that the data is the same after the restart. It checks that writes after a restart and after a compaction survive. It does not damage `wal.log` in runs that used COMPACT.

The test cannot cover one thing, and neither can you from Python on Windows. After a rename, the new **name** is stored in the folder, and the folder's bytes could in principle be lost in a real power cut even if the file's content was synced. On Linux one syncs the folder too. Here, that is a known gap, and the test acts out the power cut, it does not cut real power.

## Common mistakes

- Writing the new data into the old file. The old copy is gone before the new one is safe.
- Forgetting to sync `wal.new` before the replace. A power cut then leaves a new `wal.log` that is empty or short.
- Calling `os.replace` while the old log is still open. On Windows it fails.
- Not reopening the log after the replace, so later writes go to a closed or deleted file.
- Leaving `wal.new` around, so the size limit is missed after a crash.
- Running COMPACT inside a transaction. It must answer `ERR`, and the open transaction stays open.

## Explain it back

At which exact step does the new data become the real data? What does `os.replace` give you that deleting the old file and renaming the new one would not?
