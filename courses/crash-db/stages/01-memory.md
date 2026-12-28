## What you are building

You are about to build a small database, one stage at a time. A database is a program that stores information and gives it back when you ask. By the end of this course it will keep every write you were told succeeded, even if the program is killed or the power goes out. Then three copies of it will work together and keep going when one copy dies.

This first stage has no safety at all. The program keeps everything in memory and answers three commands. That is on purpose: you need a plain, working base before you make it strong.

The database is a key-value store. A **key** is a name, such as `colour`. A **value** is the text stored under that name, such as `blue`. You can set a key, read it back, or delete it.

## The idea

Your program is started once, with a folder name, and then it talks through text lines:

```
python main.py serve DIR
```

`DIR` is a folder where later stages will keep files. In this stage you do not need it. Your program first prints `READY`. After that it reads one line at a time from **standard input** (the text typed into, or piped into, the program) and prints exactly one line for each, which you must **flush** at once. Flushing means pushing the text out now. Without it, Python may hold your output back in a buffer and the tester would wait for ever. `print(..., flush=True)` does it.

A command is a word, then the arguments, all separated by single spaces:

```
SET colour blue
GET colour
DEL colour
```

A dictionary is enough to hold the data. The only real work is reading each line correctly. Here is a short run, typed into a finished version of this program. Lines starting with `>` are what was typed. The other lines are the answers.

```
READY
> SET colour blue
OK
> GET colour
VALUE blue
> SET motto stay calm
OK
> GET motto
VALUE stay calm
> DEL colour
OK
> GET colour
NONE
> DEL nothing
OK
> GET
ERR not a valid command here
> SET k
ERR not a valid command here
> FLY away
ERR not a valid command here
```

Notice three things. A value may contain spaces, so `SET motto stay calm` stores `stay calm`: the key ends at the first space and the value is everything after it. Deleting a key that does not exist is not an error. And a bad line gets an `ERR` answer, but the program keeps running.

## Your task

Write `serve` in `main.py`. The starter already has a `serve` that raises an error, and a `main` that calls it.

1. Create DIR if it does not exist. It may stay empty.
2. Print `READY`.
3. For each input line, remove the line ending (`\r\n` or `\n`) and nothing else. Answer as in this table.
4. When the input ends, exit with code 0.

| Line | Answer |
|---|---|
| `SET key value` | `OK` |
| `GET key` | `VALUE v` if the key is set, otherwise `NONE` |
| `DEL key` | `OK`, also when the key is missing |
| anything else | `ERR` followed by any text you like |

The exact limits:

- A **key** has 1 to 100 characters, each one of `A-Z`, `a-z`, `0-9`, `_`, `.` or `-`.
- A **value** has 1 to 1000 printable ASCII characters (from the space up to `~`). It may contain spaces inside, never at the start or end.
- Commands are written in capitals. Parts are separated by exactly one space.
- A line with a missing part, an extra part for GET or DEL, a bad key, a bad value, an empty line or an unknown word answers `ERR` and changes nothing.

A regular expression and its `fullmatch` method are a good way to check a key or a value against these rules. `fullmatch` succeeds only if the whole text fits, which is what you want.

Keep your code in a few small functions: one to read a line into a command, one to run it on the data. In the next stages you will change what happens inside, and small functions make that easy.

## How it is tested

The test starts your program, sends it lines and compares each answer. It sends valid commands, keys and values at the exact length limits, values with inner spaces, and many kinds of bad lines. Among the bad lines are an empty line, a value with a leading space (`SET a  b`), a value with a trailing space, and a value of 1001 characters. After a bad line it checks that the program still answers. It also closes the input and checks the exit code is 0.

It does not use the folder yet. Nothing from this stage survives a restart, and that is expected.

## Common mistakes

- Using `split()` on the whole line. A value with spaces then breaks into pieces. Split once, at the first space after the key.
- Forgetting to flush. The program seems to hang, because the answer is still in Python's buffer.
- Stripping all whitespace from the line. A value may not start or end with a space, but a line `SET a  b` (two spaces) has the value ` b` with a leading space, which is invalid, so it must answer `ERR`.
- Answering `NONE` for DEL of a missing key. It is `OK`.
- Letting an exception end the program on a bad line, including an empty line. Every bad line must get `ERR`.

## How real systems do it

Redis and Memcached keep their data in memory, which is why they answer so fast. A cache can afford to lose everything on a crash, but a database cannot, so the next stages add a disk log. The trade-off is speed against durability: memory is fast and forgets everything when the power goes, and disk is slow and remembers. Real servers also check every request before they act on it, the way this stage checks the key and value rules.

## Explain it back

Why must the program flush after every answer? What would a person using the database see if it did not? And why is an in-memory dictionary not yet a database you can trust? Why do real caches such as Redis accept losing data on a crash, while a database must not?
