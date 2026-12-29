<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/crux-banner-dark.svg">
    <img alt="Crux: build real systems, stage by stage" src=".github/assets/crux-banner-light.svg" width="560">
  </picture>
</p>

<p align="center">
  <a href="https://github.com/curiousvolt/crux/actions/workflows/validate.yml"><img alt="validate" src="https://github.com/curiousvolt/crux/actions/workflows/validate.yml/badge.svg"></a>
  <img alt="Python 3.14" src="https://img.shields.io/badge/python-3.14-3776ab">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-2ea44f"></a>
  <img alt="Platforms: Windows and Linux" src="https://img.shields.io/badge/platforms-Windows%20%7C%20Linux-555">
  <a href="https://crux.curiousvolt.com"><img alt="Website" src="https://img.shields.io/badge/website-crux.curiousvolt.com-f2a541"></a>
</p>

<p align="center">
  <a href="https://crux.curiousvolt.com"><b>Website</b></a> ·
  <a href="GUIDE.md"><b>Guide</b></a> ·
  <a href="#courses"><b>Courses</b></a> ·
  <a href="#quick-start"><b>Quick start</b></a> ·
  <a href="CONTRIBUTING.md"><b>Add a course</b></a>
</p>

---

**Crux** is a set of courses where you build one real project each, one stage at a time. You write all the code
yourself, in your own editor. After each stage, tests run on your own computer and check your program, often
against a real tool that already exists: zlib, SQLite, nats-server, llama.cpp. When a stage passes, the next one
opens.

- **Real projects, not exercises.** Your own gzip, a crash-proof database with Raft, lock-free queues, an LLM
  inference engine.
- **Checked against real tools.** Your gzip must open with zlib and Python's `gzip`; your LLM engine must produce the same tokens as
  llama.cpp on the same model file.
- **Every course is proven before release.** A full reference solution passes every stage, and dozens of
  deliberately broken solutions must each fail at exactly the stage meant to catch them. CI runs this on every
  push.
- **Local and private.** No account, no server. Progress, hints and solutions stay on your computer.

## Courses

| Course | You build | Language | Stages | Checked against |
|---|---|---|:-:|---|
| [`compression`](courses/compression) | Your own gzip, from counting bytes to a `.gz` file real tools can open | Python | 11 | zlib, Python's `gzip` |
| [`crash-db`](courses/crash-db) | A key-value store that survives crashes and power cuts, then a 3 or 5 member Raft cluster | Python | 14 | SQLite (durable write speed), a linearizability check cross-checked with Porcupine |
| [`msg-bus`](courses/msg-bus) | Lock-free queues measured in nanoseconds, then a TCP broker | C++ | 12 | rigtorp's SPSCQueue and MPMCQueue, nats-server |
| [`llm-engine`](courses/llm-engine) | An inference engine for the real Qwen3-0.6B model: file format, tokenizer, AVX2 kernels, threads, the transformer, sampling and chat | C++ | 14 | llama.cpp (tokens, text, speed), an exact computation checked against HF Transformers |
| [`agent-energy`](courses/agent-energy) | A calculator that predicts the energy of LLM agent designs and weighs it against quality | Python | 13 | Measured GPU runs |
| [`backtester`](courses/backtester) | A backtester that doesn't lie: next-bar fills, trading costs, leak-free data and ML signals, ending on real Bitcoin prices | Python | 15 | backtrader, scikit-learn |

Each lesson explains the idea, gives the task, says exactly how it is tested, lists common mistakes, and links 4 to
5 exact pages to read. Hints open after 7 tries and the reference solution after 10.

## Quick start

You need **Python 3.14** and **Git**. For `msg-bus` and `llm-engine` you also need **g++** (on Windows, from
[MSYS2](https://www.msys2.org)). Download only the course you want, here `compression`:

```sh
git clone --filter=blob:none --sparse https://github.com/curiousvolt/crux
cd crux
git sparse-checkout set cli ui courses/compression
python cli/crux.py start compression
```

This creates your code folder (`solutions/compression`), starts the local site and opens the course in your
browser. Next time, run only the last line. New to the terminal? **[GUIDE.md](GUIDE.md)** covers installing,
how a stage works, the folder layout and what to do when something goes wrong.

`backtester` needs one package from stage 11 on:

```sh
python -m pip install -r courses/backtester/requirements.txt
```

You can also test from the terminal:

```sh
python cli/crux.py test             # earlier stages, then the current one
python cli/crux.py test --stage lz77
python cli/crux.py status           # your progress
python cli/crux.py list c++         # search the courses
python cli/crux.py enroll compression      # track a course; `drop` stops
python cli/crux.py badge gzip      # when a course is finished: save your dot-gradient badge
python cli/crux.py verify crux-gzip.svg   # check a badge
```

## How it works

```
 lesson ──> you write code ──> crux test ──> pass ──> next stage opens
                                   │
                                   └──> fail: what was run, what was expected, what came back
```

Each stage runs your program as a separate process and checks its output, so the tests do not care how your
code is organised. A stage that measures speed compares you with the real tool on the same machine, as a ratio,
so the bar is fair on slow and fast computers alike.

Every course has a few **decision stages**. There, several designs pass, and the tests show what yours costs in bytes,
disk syncs, messages or steps, next to a limit and the least that any design could need. You predict the cost first,
measure two designs, and write down why you kept one.

Nothing is sent anywhere. The only network use is a one-time download of the tools some tests compare against
(plus the model for `llm-engine` and the price data for `backtester`), from pinned versions with checked SHA-256
hashes. Installing a course's packages with `pip` also uses the network.

## Platforms

| | Windows | Linux |
|---|:-:|:-:|
| `compression`, `crash-db`, `agent-energy`, `backtester` | yes | yes |
| `msg-bus` | yes | not yet (Winsock and Windows thread pinning) |
| `llm-engine` | yes | not yet (tests use the Windows build of llama.cpp) |

`llm-engine` downloads a 639 MB model once and needs a processor with AVX2. Each course has a Future scope page
(`courses/<course>/future.md`) on what its tests cannot check on this hardware and where else to take the project.

## Repository layout

```
cli/            the crux command, the stage runner and the local site's server
ui/             the local site (plain HTML, CSS and JavaScript)
site/           builds the read-only website into dist/
courses/<name>/
  course.json   stages, reading lists, hints
  stages/       one lesson per stage
  tests/        one test file per stage
  reference/    a full solution
  broken/       wrong solutions, each failing at a named stage
  starter/      what the learner begins with
  future.md     untested next steps
CONTRACT.md     the rules every course follows
GUIDE.md        the learner's guide
```

## Build on Crux

The `crux` command and local site use only the Python standard library, and a new course is a folder of Markdown,
JSON and test files. A course that needs a package pins it in its own `requirements.txt`. **[CONTRIBUTING.md](CONTRIBUTING.md)** walks through adding one, and `CONTRACT.md` is the full
specification. To check a course:

```sh
python cli/crux.py validate llm-engine   # reference passes all, each broken solution fails where it says
CRUX_SKIP_TIMING=1 CRUX_JOBS=2 python cli/crux.py validate llm-engine   # skip speed stages, 2 jobs at once
```

## License

[MIT](LICENSE). Use it, change it and build your own courses on it. What the tests download is not shipped with
Crux and keeps its own licenses and terms (llama.cpp, nats-server, Qwen3, backtrader, which is GPL, Binance's
market data and others).
