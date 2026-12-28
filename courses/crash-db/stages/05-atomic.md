## 1 The situation

A money transfer takes two writes: take 30 from account A, add 30 to account B. A program that stops between them loses 30. The transfer service handles many transfers a second, and every transfer must be durable before the client hears OK. Each disk sync is the expensive part: it makes the program wait until the disk confirms the data is written. So the cost per transfer is the number of syncs it needs, and the requirement is that a crash never leaves half of a transfer.

## 2 The idea

In this stage you add **transactions**: a group of changes that counts as one. Either the whole group happened or none of it did, even when the program is killed or the power fails halfway. The new commands are `BEGIN`, `COMMIT` and `ROLLBACK`. All earlier commands and the safety from stages 1 to 4 stay as they are.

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

How do you make a commit atomic on disk? Stage 3 gave you the tool: a record is either whole and correct, or it is dropped. A finished version of this stage can write a whole transaction as one record, which is what the examples below show:

Each line is one record. A plain `SET` is a record with one change. The committed transaction is the third record, with two changes. The rolled-back transaction left nothing at all. In another real run, the program was killed while a transaction with `SET balance_a 70` and `SET balance_b 30` was still open. After the restart:

```
> GET balance_a
VALUE 100
> GET balance_b
NONE
```

The plan never reached the disk, so it is simply not there.

### The material and the floor

The material here is the **disk sync**. Each sync waits until the disk confirms the data, and it is the cost that dominates a commit. Count the syncs, not the bytes: the test counts syncs.

The floor is the least number of syncs one COMMIT could possibly need, given that nothing may answer OK before the changes are safely on disk. Work it out before you write any code, from the requirement in section 1, and write the arithmetic in the `## Floor` part of your decision record. The test prints the floor it uses when you run it (section 5), so you can check yourself.

## 3 The decision

Every design below makes a commit atomic, and each one passes the crash tests. They differ in how many syncs one COMMIT costs:

- **One record per commit.** Keep the plan in memory while the transaction is open. At COMMIT, write one record with all the changes and one checksum, then sync once. Simple, and one sync.
- **A journal first.** At COMMIT, write the changes to a separate journal file and sync it. Then append the changes to the log and sync it. Then delete the journal, which is the moment the commit is complete. At startup, a complete journal is applied again. This is the idea SQLite's rollback journal uses (see section 6). More code, and more syncs.
- **Sync each change as it comes.** Each SET inside the transaction is synced at once, and COMMIT syncs again. Simple to write, and it costs one sync for every change.

Choose one, and say why in your record. The cost you pay for each design is the number of syncs; the cost of the extra code is yours to judge.

## 4 The limits

The test is `commit_syncs` in `tests/s05.py`. It runs one plain SET, then the same SET followed by BEGIN, three SETs and COMMIT. The difference in syncs is what one COMMIT of three changes costs. The limit is **at most 3 syncs** for that COMMIT. The test also checks that every command answers OK, so a design cannot skip work to pass.

Question the requirement. Who needs the sync before OK? The transfer service needs a client to know that a transfer which got OK will survive a power cut, so a sync before OK is not optional. Now the limit: why 3 and not 1? Write in your record which requirement you would change first if the limit were too tight for your link or disk, and what it would cost you.

## 5 Measure it

Run your solution and read the INFO line. It shows the syncs for one COMMIT, the limit, the floor, and the multiple of the floor:

```
python3 cli/runner.py --course crash-db --stage atomic --solution DIR
```

`DIR` is your solution folder. Write the multiple of the floor in your record. Then change the design and run again, before and after each change.

Delete before optimising: name one sync in your design that you could remove without losing the guarantee of section 1. If you cannot name one, say why each sync is needed. Break it: what happens if the power is cut after the journal is written but before the log is synced? Work it through on paper, and write the answer in your record.

## How it is tested

The test commits transactions of different sizes and kills your program at different moments: in the middle of a transaction, right after COMMIT, and with a power cut (files are cut back to their last synced size). It damages `wal.log` by cutting it or by changing a byte, as in stage 3. After each restart it checks that every transaction is fully there or fully gone, never partly. It also checks the ERR cases and that GET inside a transaction sees the transaction's own changes.

## Common mistakes

- Writing each SET in a transaction to the log as it comes. A crash then leaves half.
- Writing the commit as several records. Then the cut can fall between them. It must be one record, with one checksum, or a journal design that is applied whole.
- Applying the changes to the live data before they are safely written, or forgetting to apply them after.
- Letting a rolled-back change leak into the live dictionary.
- Answering OK to a second BEGIN.
- Forgetting that a plain SET outside a transaction still has to be logged and synced at once.

## How real systems decide

SQLite's rollback journal (its "Atomic Commit" page, read at https://www.sqlite.org/atomiccommit.html) is the second design above. The page says the journal is flushed twice before the database changes: "two separate flush (or fsync()) operations are required", and that the database file is flushed once more afterwards. It names the deletion of the journal as the instant the transaction commits. So SQLite's journal design costs three flushes per commit, against the one of a single record. The same page describes what a crash does: if the journal is complete on disk the transaction is rolled back, and if the journal was deleted it appears committed.

SQLite's WAL mode, described at https://www.sqlite.org/wal.html, is a different design: a checkpoint "takes content from the WAL file and transfers it back into the original database file", and the default automatic checkpoint runs when the WAL reaches 1000 pages. Read that page to compare its syncs per commit with the journal's.

## Explain it back

Answer in your own words, with the numbers from your runs:

1. Work out the floor for one COMMIT of three changes. Why can no design reach it if a change must be on disk before OK?
2. Why does the journal design need two syncs before the database changes, and what does the second one protect against?
3. Which of the three designs gives the best cost in syncs, and which gives the simplest recovery? Why is the balance different on a machine with a slow disk?
4. The limit is 3 syncs. Name a workload (many small transfers, large batches, a shared disk) where you would tighten or loosen it, and say which design you would then choose.
