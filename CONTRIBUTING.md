# Adding a course to Crux

A Crux course is a folder under `courses/`. It should need nothing beyond Python 3.14's standard library. If the
work calls for a package, pin it in `courses/<slug>/requirements.txt` and name it in the lesson where it is first
needed. This page walks through making one. [CONTRACT.md](CONTRACT.md) is the full specification; where the two differ, the contract
wins.

## What makes a good course

- **One real project,** built in 10 to 15 stages, each a small working step on the previous one.
- **Checked against a real tool where possible.** Compare the learner's output with zlib, SQLite, llama.cpp
  or whatever already does the job well. Compare speed as a ratio to that tool on the same machine, never as
  a fixed number of seconds.
- **Proven before release.** A reference solution passes everything, and broken solutions show that each stage
  catches the mistakes it is meant to catch.

## 1. Lay out the folder

```
courses/my-course/
  course.json      the stage list
  stages/          01-first-id.md, 02-second-id.md, ...
  tests/           s01.py, s02.py, ...
  reference/       a full solution, with crux.json
  broken/<name>/   wrong solutions, each with crux.json and broken.json
  starter/         what the learner begins with, with crux.json
  future.md        what the tests cannot check, and where the project could go next
```

`crux.json` says how to run a solution: `{"course": "my-course", "run": ["python", "main.py"]}`. The runner
adds the stage's arguments to that command.

## 2. Write course.json

```json
{
  "slug": "my-course",
  "title": "Build your own ...",
  "summary": "One sentence on what the learner ends up with.",
  "language": "Python",
  "checked_against": ["the real tool"],
  "parts": [{"title": "First part", "from": 1}],
  "stages": [
    {
      "n": 1,
      "id": "first-id",
      "title": "Short title",
      "summary": "One sentence.",
      "lesson": "stages/01-first-id.md",
      "test": "tests/s01.py",
      "command": "python main.py do-something IN",
      "reading": [{"title": "...", "url": "https://...", "where": "Which part of the page to read, and why."}],
      "hint": "Markdown, shown after 7 tries.",
      "solution_files": ["main.py"]
    }
  ]
}
```

Give every stage 4 to 5 reading links, each to an exact page with a `where` that says what to look for. Add
`"timing": true` to a stage that measures speed, so it runs alone and can be skipped on noisy machines.

## 3. Write the lessons

Each `stages/NN-id.md` has these sections, in this order: **What you are building**, **The idea**, **Your task**,
**How it is tested**, **Common mistakes**, **Explain it back**. Stick to the Markdown the site renders: `##` and
`###` headings, paragraphs, lists, fenced and inline code, bold, links and simple tables.

A stage that holds a real choice is a **decision stage**: it has `"decision": true` in `course.json`, its own list of
sections, and measured costs. [COURSE_STANDARD.md](COURSE_STANDARD.md) says when a stage is one and what it needs.

## 4. Write the tests

Each `tests/sNN.py` defines `run(ctx)` and raises `Fail` on the first problem:

```python
from crux_test import Fail

def run(ctx):
    data = bytes(ctx.rng.randrange(256) for _ in range(1000))
    path = ctx.write("input.bin", data)
    result = ctx.run("freq", path, about="1000 random bytes")
    if result.lines() != my_expected_counts(data):  # your own answer, from the standard library
        raise Fail("`freq` printed the wrong counts.", expected=..., actual=...)
```

`ctx.run` starts the learner's program and waits for it. `ctx.start` keeps it running, for servers and other
long-running programs. Use `ctx.tmp` for files and `ctx.rng` for random data, so a failure can be repeated
with the same seed. Write messages for a beginner: what was run, what was expected, what came back. Tests never
import from `reference/`.

A cost, such as syncs or messages, is recorded with `ctx.measure(name, value, unit, floor, limit, think=...)`. It is
printed under the result, and a value over its limit fails the stage. `ctx.run(..., count="steps")` counts the lines of
the learner's Python code that ran, and `count="memory"` the most bytes its objects held. Both are the same on every
machine, so they can replace a time limit.

Run one stage on its own while you write it:

```sh
python cli/runner.py --course my-course --stage first-id --solution courses/my-course/reference
```

## 5. Add broken solutions

Each `broken/<name>/` is a copy of the reference with one realistic mistake, plus a `broken.json`:

```json
{"fails_stage": "first-id", "why": "Counts characters instead of bytes"}
```

It must pass every stage before `fails_stage` and fail at that one. Aim for 2 or more per stage, each a mistake
a learner would really make. If a broken solution passes when it should fail, the test has a hole: fix the
test, not the broken solution.

## 6. Validate

```sh
python cli/crux.py validate my-course
```

This passes only when the reference passes every stage and every broken solution fails exactly where it says.
Set `CRUX_JOBS` to limit how many run at once, and `CRUX_SKIP_TIMING=1` to skip speed stages.

Before a course is released, a fresh learner (a person, or an agent that sees only the starter and the lessons)
should complete it, and the lessons should be fixed wherever they got stuck.

## 7. Wire it in

- Add the course to the `matrix` in `.github/workflows/validate.yml`, so CI validates it on every push.
- Add a row to the course table in `README.md` and the course name to `GUIDE.md`.
- Optionally give it an icon in `ICON_PATHS` in `ui/app.js`.
- `python site/build.py` builds the read-only website with the new course included.

Open a pull request with the validation output.
