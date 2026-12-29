## What you are building

A program that is killed in the middle of a write leaves a half-written record at the end of its log. A disk can also change a byte. In this stage your database learns to notice damage in `wal.log`, keep everything before it, ignore everything after it, and carry on working.

Stages 1 and 2 stay as they are. You are only changing how the log is written and read.

## The idea

Suppose the log has three records, and the program was killed while it was writing the third. The file ends in the middle of a line. If your reader trusts every line, it may crash on that half line, or worse, read it as a different change. A reader must be able to tell: "this record is whole and correct" or "this one is damaged".

The tool for that is a **checksum**. A checksum is a small number worked out from some bytes. If the bytes change, the number almost always changes. Python has one built in: `zlib.crc32`, which returns a 32-bit number called a CRC. Here are three real results:

```
b'hello'   3610a686
b'hellp'   bb18ab73
b'hello.'  0a39d4f1
```

One changed letter, or one added character, gives a completely different number. So the plan is: when writing a record, work out the checksum of its bytes and store it with the record. When reading, work it out again and compare. If they are not equal, the record is damaged.

A log written like that can look like this. Each line is eight hex digits, a space, then the record as JSON. This is a real log from a finished version, after `SET colour blue`, `SET motto stay calm` and `DEL colour`. Your layout may differ; this is only one way:

```
c50d6a34 [["colour","blue"]]
1ca98c21 [["motto","stay calm"]]
e7bd7560 [["colour",null]]
```

Now two real damage tests on that file. First, one letter in the second record was changed from `s` to `S`. After a restart, the first record is accepted and the second fails its check, so everything from it on is dropped:

```
> GET colour
VALUE blue
> GET motto
NONE
```

Second, the last five bytes were cut off. The third record is now short, fails its check, and is dropped:

```
> GET colour
VALUE blue
> GET motto
VALUE stay calm
```

Why drop everything after the first bad record? Because the records after it may depend on it, and you cannot tell which. Keeping the safe, known-good prefix is the honest choice. This has a cost you should know about: **a changed byte in the middle of the log drops every record after it**, including good ones. Some real databases refuse to start in that case and ask a person to decide. Yours keeps going with what it can prove.

There is one more step that people forget. After you find the damage, the bad bytes are still in the file. If you now append a new record after them, the next restart stops at the same bad bytes and never reaches your new record. So when you find damage, **cut the file off at the end of the last good record**, and then add new records there.

## Your task

1. Every record is written with a checksum that covers the bytes of the record, and the checksum is in a fixed format, so that the reader always finds it in the same place.
2. On start, read the log from the top. Each record must be complete, its checksum must match, and the record must be readable. Stop at the first record where any of this fails.
3. Keep the records before that point and replay them. Everything from the bad record on, including later records that look fine, is dropped.
4. Cut the file back to the end of the last good record, so that new records go right after it.
5. A damaged log must never stop the program from starting. No exception from bad data may escape. A changed byte might be inside the JSON, or turn a character into something that is not valid text.

The rule the test checks: after damage, the content must be exactly what it was after the first j changes, where j is the number of records that were undamaged before the damage. It is also accepted if it equals the state after j plus one changes. The extra one allows a damaged record that still reads correctly, for example when only its final newline was cut and your layout can live without it. Either answer passes. Nothing after the damage may be used.

New writes after such a start must survive the next restart.

## How it is tested

The test writes some changes, stops your program, then damages only `wal.log`: it cuts the file at some byte, or changes one byte somewhere. It then starts your program and compares its content to the expected prefix. After that it writes more, restarts again and checks the new writes are there. It tries many cut points and many changed bytes. It damages only `wal.log`, and only in runs where COMPACT (stage 6) was not used.

## Common mistakes

- A checksum over the line including the checksum itself.
- Writing checksums with different widths, so that they can not be compared as text. A fixed format keeps them the same length.
- Only handling a cut at the end, and not a changed byte in the middle.
- Letting `json.loads` raise on garbage and crash the program.
- Skipping a bad record and reading on. The rule is to stop at the first bad record.
- Forgetting to cut the file, so the next restart hides new records behind the damage.

## How real systems do it

SQLite stores a checksum with every frame of its WAL file, and PostgreSQL's WAL records carry checksums too. A checksum finds accidental damage such as a torn write or a bad sector, but it is not a defence against someone changing the file on purpose. The usual choice after a damaged record is to stop there and keep the good prefix, which is what this stage asks for.

## Explain it back

Why does one changed letter give a very different checksum? Why is it safer to drop everything after the first damaged record than to skip only the bad one? What would be lost, and what would be safe? Why would a checksum not protect you if someone edited the log on purpose?
