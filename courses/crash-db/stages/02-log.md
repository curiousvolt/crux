## What you are building

Right now, if your program stops, everything it knew is gone. In this stage the database writes each change to a file before it says `OK`, and when it starts it reads that file to get its data back. After this stage, a write that was answered `OK` survives the program being killed.

All the commands and answers from stage 1 stay exactly the same. The only new thing is the file.

## The idea

Picture this. A person sends `SET balance 100`, your program answers `OK`, and a second later the program is killed. When it starts again, `GET balance` says `NONE`. The person was told the write worked, so that is a lie. A database must not lie like this.

The fix is old and simple: a **log**. A log is a file where you only ever add to the end. Before you answer `OK` to a change, you write a line describing the change to the log. When the program starts, it reads the log from the top and repeats every change on an empty dictionary. At the end, the dictionary is what it was before the stop. This is called **replay**. A log kept for this purpose is often called a **write-ahead log**, or WAL, because the write goes ahead of everything else.

Here is a real session. A finished version of this database was fed three changes and then killed, with no warning:

```
READY
> SET colour blue
OK
> SET motto stay calm
OK
> DEL colour
OK
```

Then it was started again on the same folder:

```
READY
> GET colour
NONE
> GET motto
VALUE stay calm
```

The deleted key stayed deleted and the other key came back, because the log held all three changes in order and replay ran them in order. A DEL must be logged too. If you only logged the SET lines, the deleted key would come back.

There is one trap, and it is the main lesson of this stage. When Python writes to a file, it usually does not write at once. It keeps the bytes in a buffer in your program and writes them later. If the program is killed in between, the buffer is lost. You can see this with a tiny test that writes one line and then ends the way a kill does:

```
no flush: 0
flush: 8
```

The first number is the file size when the program ended without `flush()`. The second is the size when `f.flush()` was called before it ended. So: after each write, call `flush()` before you answer.

## Your task

Make the program keep its changes in `DIR/wal.log`.

1. On start, DIR is created if needed, and `DIR/wal.log` is opened so that new records are added to the end and old ones are kept. Binary mode is fine. A file that does not exist yet is created.
2. Read the log from the top and replay every record to rebuild the dictionary. `READY` is printed only after the replay is finished.
3. For each valid `SET` or `DEL`, one record is written to the end of the log and flushed to the file, and only then is `OK` answered.
4. The file must only grow. In this stage it is never rewritten or shortened.
5. Each record is one line. The layout is yours to choose. Values are printable ASCII, so a value never contains a newline, and one line of JSON per change is an easy choice.

Everything that was true in stage 1 stays true: bad lines answer `ERR` and change nothing, so they must not be logged. `GET` changes nothing, so it is not logged either.

Keep the writing of a record in its own small function, or its own file such as `wal.py`. In the next two stages you will make this part much stronger, and you will want to find it quickly.

## How it is tested

The test sends many changes, kills your program straight after an `OK`, starts it again on the same folder and checks that every confirmed change is there and every deleted key is gone. It repeats this with different numbers of changes and with spaces in values. It also looks at `wal.log` in the folder: the file must be there, and it must only ever grow.

A kill here is a program kill. The operating system is still running, so bytes that your program handed to it are safe. The case where the whole machine loses power is stage 4.

## Common mistakes

- Answering `OK` first and writing later. If the kill comes between, you lied.
- Writing but not flushing. The test then finds an empty log.
- Opening with mode `"w"`. It erases the file every time the program starts. You want the file to keep its old records.
- Not logging DEL.
- Logging a bad command. It must change nothing.
- Printing `READY` before replay is finished.
- Forgetting that one process can end with half a line written if it is killed in the middle of a write. You will deal with that in stage 3, so do not worry yet.

## How real systems do it

PostgreSQL and SQLite both write a log of changes, called the write-ahead log, before they change the main data. The main data files can then be rebuilt from the log after a crash. Appending to the end of a file is much faster than changing data in the middle of it, because the disk and the operating system both handle sequential writes well. The cost is that the log grows, and replay takes longer the more records it holds. Later stages solve the growth problem with compaction, and the course's future notes mention snapshots.

## Explain it back

Why is it enough to log only the changes and not the whole dictionary? What does replay do if the log has the same key set ten times? And why does the order of the log matter? What does a database gain by appending to a log instead of changing the data in place?
