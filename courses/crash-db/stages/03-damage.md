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

One changed letter, or one added character, gives a completely different number. So the plan is: when writing a record, work out the checksum of its bytes and write the checksum in front of it. When reading, work it out again and compare. If they are not equal, the record is damaged.

A log written like that looks like this. Each line is eight hex digits, a space, then the record as JSON. This is a real log from a finished version, after `SET colour blue`, `SET motto stay calm` and `DEL colour`. Your layout may differ; this is only one way:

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

There is one more step that people forget. After you find the damage, the bad bytes are still in the file. If you now append a new record after them, the next restart stops at the same bad bytes and never reaches your new record. So when you find damage, **cut the file off at the end of the last good record** (`file.truncate(size)`), and then add new records there.

## Your task

1. Change how you write a record: the checksum first, then the record, one record per line. The checksum must cover the bytes of the record.
2. Change how you read the log. Go through it from the top. For each line, check that it ends with a newline, that the checksum is well formed and equals the one you work out, and that the record itself can be read. Stop at the first line where any of this fails.
3. Keep the records before that line and replay them. Everything from the bad line on, including later lines that look fine, is dropped.
4. Cut the file back to the end of the last good record, then continue.
5. A damaged log must never stop the program from starting. Do not let any exception from bad data escape. The changed byte might be inside the JSON, or turn a character into something that is not valid text.

The rule the test checks: after damage, the content must be exactly what it was after the first j changes, where j is the number of records that were undamaged before the damage. It is also accepted if it equals the state after j plus one changes. The extra one allows a damaged record that still reads correctly, for example when only its final newline was cut and your layout can live without it. Either answer passes. Never use anything after the damage.

New writes after such a start must survive the next restart. That is why you cut the file.

## How it is tested

The test writes some changes, stops your program, then damages only `wal.log`: it cuts the file at some byte, or changes one byte somewhere. It then starts your program and compares its content to the expected prefix. After that it writes more, restarts again and checks the new writes are there. It tries many cut points and many changed bytes. It damages only `wal.log`, and only in runs where COMPACT (stage 6) was not used.

## Common mistakes

- A checksum over the line including the checksum itself.
- Comparing checksums as text but writing them with different widths. Use a fixed width such as `%08x`.
- Only handling a cut at the end, and not a changed byte in the middle.
- Letting `json.loads` raise on garbage and crash the program.
- Skipping a bad record and reading on. The rule is to stop at the first bad record.
- Forgetting to cut the file, so the next restart hides new records behind the damage.

## Explain it back

Why does one changed letter give a very different checksum? Why is it safer to drop everything after the first damaged record than to skip only the bad one? What would be lost, and what would be safe?
