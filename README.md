# Crux

Build real systems yourself, stage by stage. Each course is one project. You write the code; the tests run on
your own computer and check your work, often against a real tool that already exists.

| Course | You build | Checked against |
|---|---|---|
| `compression` | Your own gzip, from counting bytes to a `.gz` file real tools can open | zlib and Python's `gzip` |
| `crash-db` | A key-value store that survives crashes and power cuts, then a 3 or 5 member Raft cluster | SQLite (durable write speed), a linearizability check cross-checked with Porcupine |
| `msg-bus` | Lock-free queues in C++, measured in nanoseconds, then a TCP broker | rigtorp's SPSCQueue and MPMCQueue, nats-server |
| `llm-engine` | An inference engine for the real Qwen3-0.6B model in C++: file format, tokenizer, AVX2 kernels, threads, the transformer, sampling and chat | llama.cpp (tokens, greedy text, speed), logits from an exact computation checked against HF Transformers |
| `agent-energy` | A calculator that predicts the energy of LLM agent designs and weighs it against quality | Measured GPU runs |

Every course is validated before release: a full reference solution passes every stage, and dozens of
deliberately broken solutions must each fail at exactly the stage that should catch them.

## Start

**New here? Read [GUIDE.md](GUIDE.md)**: what to install, how a stage works, the folder layout, testing from
a terminal and what to do when something goes wrong. The same guide is on the
[website](https://crux.curiousvolt.workers.dev/#/guide).

You need Python 3.14 and Git. For `msg-bus` and `llm-engine` you also need g++ (on Windows, from [MSYS2](https://www.msys2.org)).
To download only the course you want (here `compression`):

```
git clone --filter=blob:none --sparse https://github.com/curiousvolt/crux
cd crux
git sparse-checkout set cli ui courses/compression
python cli/crux.py start compression
```

This sets up your code folder (`solutions/compression`), starts the local site and opens the course in your
browser. Next time, run only the last line. `python cli/crux.py start crash-db` downloads and starts another
course.

Progress, hints and solutions stay on your computer. Nothing is sent anywhere, except that some tests download
the third-party tools they compare against from GitHub once, at pinned versions with checked SHA-256 hashes.

## Platforms

Windows is the main platform; the Python courses also run on Linux. `msg-bus` is Windows-only for now (Winsock
and Windows thread pinning), and so is `llm-engine` (its tests use the Windows build of llama.cpp; it downloads the
639 MB model once, and needs a processor with AVX2). Each course has a Future scope page (`courses/<course>/future.md`) with what the tests
cannot check on this hardware, and where else to try it.

## For course authors

`python cli/crux.py validate COURSE` checks a course: the reference must pass every stage and each broken
solution must fail where its `broken.json` says. Set `CRUX_SKIP_TIMING=1` to skip speed stages on noisy machines,
and `CRUX_JOBS` to limit parallel jobs. `python site/build.py` builds the read-only website into `dist/`. See
`CONTRACT.md` for the rules every course follows.
