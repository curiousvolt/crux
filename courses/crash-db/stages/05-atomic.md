## What you are building

Some changes only make sense together. Moving 30 from one account to another is two writes: take 30 from A, add 30 to B. If the program stops between them, 30 has vanished. In this stage you add **transactions**: a way to group changes so that after any crash, all of them are there or none of them are.

New commands are `BEGIN`, `COMMIT` and `ROLLBACK`. All earlier commands and all the safety from stages 1 to 4 stay as they are.

## The idea

A **transaction** is a group of changes that count as one. The word for the property you want is **atomic**: it cannot be split. Either the whole group happened, or none of it did. There is no state in between, even when the program is killed or the power fails halfway.

The sequence of commands looks like this:

```
BEGIN        start a group
SET a 70     change, but not yet final
SET b 30     change, but not yet final
COMMIT       make the whole group final
```

Until `COMMIT` answers `OK`, the changes are only a plan. `ROLLBACK` throws the plan away. Here is a real session. The two accounts start at 100 and 0.

```
READY
> SET balance_a 100
OK
> SET balance_b 0
OK
> BEGIN
OK
> SET balance_a 70
OK
> SET balance_b 30
OK
> GET balance_a
VALUE 70
> ROLLBACK
OK
> GET balance_a
VALUE 100
> BEGIN
OK
> SET balance_a 70
OK
> SET balance_b 30
OK
> COMMIT
OK
> GET balance_b
VALUE 30
> COMMIT
ERR not a valid command here
> BEGIN
OK
> BEGIN
ERR not a valid command here
```

Look at the details. Inside a transaction `SET` answers `OK`, and `GET` already sees the new value, 70, but that is only what the person inside the transaction sees. After `ROLLBACK`, the old value is back. A `COMMIT` with no open transaction is an error, and so is a second `BEGIN` while one is open.

How do you make a commit atomic on disk? You already have the tool. In stage 3 you learned that a record is either whole and correct or it is dropped. So: **write a whole transaction as one record**. Keep the plan in memory while the transaction is open. At `COMMIT`, write one record that holds all the changes, with one checksum over all of it, then sync, then answer `OK`. If the program stops before the record is fully on the disk, the checksum fails at the next start and the whole record is dropped. If it is on the disk, all of it is. Here is the real log that session left behind, from a finished version (yours may look different):

```
1250c282 [["balance_a","100"]]
cf640fe3 [["balance_b","0"]]
bff94d51 [["balance_a","70"],["balance_b","30"]]
```

Each line is one record. A plain `SET` is a record with one change. The committed transaction is the third record, with two changes. The rolled-back transaction left nothing at all. In another real run, the program was killed while a transaction with `SET balance_a 70` and `SET balance_b 30` was still open. After the restart:

```
> GET balance_a
VALUE 100
> GET balance_b
NONE
```

The plan never reached the disk, so it is simply not there.

### What a commit costs

The expensive part of a commit is the **sync**: your program stands still until the disk says that the data is safe. Time it on your own machine before you go on. Write a few bytes to a file and sync it, 1,000 times, and divide. That number, times the syncs in one commit, is the least a client waits.

The floor is one sync, whether the transaction holds 3 changes or 30, because nothing may answer `OK` before the disk has it. One record reaches that floor. This is not a matter of taste: no other design is cheaper or safer here, so there is nothing to weigh. Knowing that is worth as much as knowing how to choose.

SQLite pays more, because it keeps its data in place in one file instead of adding to a log. Before it changes that file, it saves the **old** content in a second file, the rollback journal. If the power fails, it puts the old content back. With full safety that takes two syncs of the journal and one of the database, and the commit happens at the moment the journal is deleted ([SQLite: Atomic Commit](https://www.sqlite.org/atomiccommit.html)). Its newer mode, WAL, adds to a log as you do.

## Your task

1. `BEGIN` starts a transaction and answers `OK`. While one is open, `SET` and `DEL` answer `OK` and are kept in memory only. Nothing is written to the log.
2. `GET` inside a transaction sees the transaction's own changes first, then the stored data. A key deleted inside the transaction answers `NONE`.
3. `COMMIT` writes all the changes as one record (in the order they were made, the last change to a key winning), syncs, applies them to the live data, and answers `OK`. A transaction with no changes may answer `OK` and write nothing.
4. `ROLLBACK` drops the planned changes and answers `OK`.
5. `BEGIN` inside a transaction, and `COMMIT` or `ROLLBACK` with none open, answer `ERR` and change nothing. The open transaction, if any, stays open.
6. If the input ends while a transaction is open, the transaction is dropped. Exit code 0 as always.
7. After any kill, power cut or damage of `wal.log`, a transaction is entirely there or entirely absent.

The log must still follow stage 3 and 4: checksums, a cut-off of the damaged tail, a sync before `OK`.

## How it is tested

The test commits transactions of different sizes and kills your program at different moments: in the middle of a transaction, right after `COMMIT`, and with the power cut act from stage 4 (files are cut back to their last synced size). It damages `wal.log` by cutting it or by changing a byte, as in stage 3, but only when COMPACT was not used. After each restart it checks that every transaction is fully there or fully gone, never partly. It also checks the `ERR` cases and that `GET` inside a transaction sees the transaction's own changes.

It counts your syncs too. A commit of 3 changes and one of 30 may cost at most 3 syncs each. That leaves room for a journal, and none for a sync for every change.

## Common mistakes

- Writing each `SET` in a transaction to the log as it comes. A crash then leaves half.
- Writing the commit as several records. Then the cut can fall between them.
- Applying the changes to the live data before they are safely written, or forgetting to apply them after.
- Letting a rolled-back change leak into the live dictionary.
- Answering `OK` to a second `BEGIN`.
- Forgetting that a plain `SET` outside a transaction still has to be logged and synced at once.

## Explain it back

1. Why does a single record give you all-or-nothing without any extra machinery? What would break if the commit were two records, one after the other?
2. How long does one sync take on your machine, and how many commits a second does that allow at most?
3. SQLite's journal holds the old content, and your log holds the new. What does each of them do with a half-finished commit after a power cut?
