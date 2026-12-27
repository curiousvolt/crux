# Crux build contract

Everyone builds against this file. If something here is wrong or unclear, report it; do not work around it silently.
The `crux` command and server need Python 3.14 and its standard library only: no packages, no Node. A course should need no more than that unless the work calls for a package, which it then pins in `courses/<slug>/requirements.txt` and names in the lesson where it is first needed. The website and app source in `web/` uses Astro, Svelte and TypeScript, and is built by contributors into plain files that are committed (`ui/` for the app), so `python cli/crux.py start` works without Node. Windows is the main platform.

## 1. Folders and owners

| Folder | Holds |
|---|---|
| `cli/` | `crux.py` (commands), `runner.py` (runs one stage), `progress.py`, `server.py`, `catalog.py`, `cruxie.py` (the tutor's setup and prompt), `llm.py` (model providers), `crux_test.py` (test helper, fixed) |
| `courses/compression/course.json` | Stage list (fixed) |
| `courses/compression/stages/` | Lessons, `NN-id.md` |
| `courses/compression/tests/` | `s01.py` to `s11.py` |
| `courses/compression/reference/` | Full solution, with `crux.json` |
| `courses/compression/broken/<name>/` | Wrong solutions, each with `crux.json` and `broken.json` |
| `courses/compression/starter/` | What the learner begins with |
| `ui/` | The built app: static files the server serves. Today `index.html`, `styles.css`, `app.js`; from phase 3 it is built from `web/apps/app` and committed |
| `web/` | Contributor-only source (npm workspaces): `packages/design` (colour tokens, bundled fonts, textures), `apps/site` (public website), `apps/app` (the app). `web/generated/catalog.json` is made by `cli/catalog.py` and checked in |
| `data/` | `progress.json`, `tutor.json` (Cruxie setup, holds the API key), `goal.json`; not in git |

## 2. A solution folder

`crux.json`: `{"course": "compression", "run": ["python", "main.py"]}`. The run command is started in the solution folder with the stage arguments added. When `run[0]` is `python`, the runner uses its own `sys.executable`.

`broken.json`: `{"fails_stage": "lengths", "why": "Merges the two largest counts instead of the two smallest"}`. A broken solution must pass every stage before `fails_stage` and fail at that one.

## 3. Commands the learner's program must support

File arguments are paths. Programs read and write files as raw bytes. Text output is ASCII, one item per line, single spaces; the tester ignores `\r` and trailing whitespace. Exit code 0 means success. Except where stated, inputs are valid.

| # | id | Command | Result |
|---|---|---|---|
| 1 | `frequencies` | `freq IN` | Prints `byte count` for each byte value present, in increasing byte order. Empty file prints nothing. |
| 2 | `lengths` | `lengths IN` | Prints `byte length` (Huffman code length) for each byte present, in increasing byte order. Any optimal answer is accepted. One distinct byte gets length 1. Empty prints nothing. |
| 3 | `bits` | `pack IN OUT` and `unpack IN OUT N` | `pack`: IN is ASCII `0`/`1` with no newline; OUT is packed bytes, first bit in the lowest bit of the first byte, unused high bits 0. `unpack`: writes the first N bits of IN as ASCII `0`/`1`. |
| 4 | `codes` | `codes IN` | IN has lines `symbol length`. Prints `symbol code`, code as a bit string, in increasing symbol order, by RFC 1951 section 3.2.2. Length 0 means unused and is not printed. |
| 5 | `huffman` | `huff-encode IN OUT` and `huff-decode IN OUT` | Round trip gives the same bytes. The header layout is the learner's choice, but the encoded file may be at most the optimal bits rounded up to bytes plus 1300 bytes. |
| 6 | `lz77` | `lz77 IN` | Prints `L byte` for a literal or `M length distance` for a match. Length 3 to 258, distance 1 to 32768. Distance may be smaller than length (overlap). Must find real repeats. |
| 7 | `deflate-fixed` | `deflate-fixed IN OUT` | Raw DEFLATE (no zlib header) using only fixed Huffman blocks (BTYPE 01), with LZ77 matches. |
| 8 | `limit` | `limit MAX IN` | IN has lines `symbol count` (counts above 0). Prints `symbol length` in increasing symbol order. No length above MAX. With 2 or more symbols the code is complete (sum of 2^-length is exactly 1). If plain Huffman already fits in MAX, the total cost must be optimal. One symbol gets length 1. Input always satisfies symbols <= 2^MAX. |
| 9 | `deflate-dynamic` | `deflate IN OUT` | Raw DEFLATE using only dynamic Huffman blocks (BTYPE 10), including for an empty file. |
| 10 | `inflate` | `inflate IN OUT` | Decodes raw DEFLATE: stored, fixed and dynamic blocks, several blocks. Truncated or invalid data gives a nonzero exit code. |
| 11 | `gzip` | `gzip IN OUT` and `gunzip IN OUT` | RFC 1952, one member. `gunzip` accepts the optional header fields and exits nonzero if the CRC32 or size is wrong. |

Learners write the algorithms themselves: no importing `zlib`, `gzip`, `bz2`, `lzma`, `zipfile`, `tarfile` or `zstd`/`compression`, or calling `codecs` for them, in `reference/`, `broken/` or `starter/`. Only tests may use them.

Speed: each command finishes in 10 seconds for inputs up to 100 KB. Tests use nothing larger.

## 4. Tests

Each `tests/sNN.py` defines `def run(ctx) -> None` and raises `Fail` on the first problem. See `cli/crux_test.py` for `Fail` and `Ctx`. Tests never import from `reference/`. Messages are written for a beginner: what was run, what was expected, what came back.

## 5. Runner

`python cli/runner.py --course compression --stage ID --solution DIR [--seed N]` runs one stage, prints one JSON object on stdout, logs on stderr:

```json
{"stage": "lengths", "passed": false, "message": "...", "expected": "...", "actual": "...", "duration_ms": 412}
```

`expected` and `actual` are strings or null, cut to 2000 characters. Exit code: 0 passed, 1 failed, 2 fault in the tester itself (the JSON then has `"error": true`). A crash, timeout or bad output from the learner's program is a 1, never a 2.

## 6. Commands

| Command | Does |
|---|---|
| `python cli/crux.py start compression [DIR]` | Begin or continue: sets up the solution folder (default `solutions/compression`, or the recorded one), starts the local site and opens the course in the browser |
| `python cli/crux.py init compression DIR` | Copies `starter/` to DIR (refuses a non-empty DIR) and records DIR as the solution folder |
| `python cli/crux.py test [--stage ID]` | Runs all earlier passed stages, then the current stage. Solution folder is the current folder if it has `crux.json`, else the recorded one |
| `python cli/crux.py validate compression` | Reference passes all stages; each broken solution passes the stages before `fails_stage` and fails there. Exit 0 only if all hold |
| `python cli/crux.py serve [--port 8787]` | Site and API on 127.0.0.1 only |
| `python cli/crux.py status` | Prints progress |
| `python cli/crux.py list [WORDS]` | All courses, or those matching every word |
| `python cli/crux.py enroll COURSE`, `drop COURSE` | Ticks or unticks "I'm working on this" |
| `python cli/crux.py badge COURSE [--out FILE]` | Writes the dot-gradient badge (SVG) of a finished course. Exit 1 while stages are open |
| `python cli/crux.py verify FILE` | Checks a badge or build log: hash, dots, stage order and the course's stage list. Exit 0 only if all hold |

## 7. Progress, tries, hints

`data/progress.json`:

```json
{"version": 1, "courses": {"compression": {"solution_dir": "P:\\work\\c", "stages": {
  "frequencies": {"status": "passed", "attempts": 2, "passed_at": "2026-12-11T10:20:00Z", "last_fingerprint": "...", "last_result": {}}}}}}
```

- A course entry may have `"enrolled"` (true or false): the learner's "I'm working on this" tick. Starting or testing a course sets it. Without it, a course counts as enrolled if it has a code folder or any passed or tried stage. Totals, the progress page and the review queue cover enrolled courses only. Unticking deletes nothing.
- Status is `locked`, `current` or `passed`. The first stage starts `current`. Passing makes the next one `current`.
- An attempt is a failed run of the current stage whose code fingerprint differs from the last counted one. The fingerprint is a SHA-256 over the names and contents of the solution's files, skipping `__pycache__`, `.git` and dotfiles. Tester faults, earlier-stage failures and the untouched starter code are not attempts.
- A failing earlier stage is a regression: report it, stop, and do not run or unlock the current stage. Its status stays `passed`.
- Hint is available when attempts >= 7 or the stage is passed. Solution is available when attempts >= 10 or the stage is passed.
- Files are written to a temporary file and then replaced.

## 8. Local API

JSON, served with the UI from the same origin. Every path below is also served under `/api/v1/` (for example `/api/v1/courses`); new clients use `/api/v1/`, and the unversioned paths stay as aliases. Breaking changes will go to `/api/v2/`. Reject any request whose `Host` is not `127.0.0.1:PORT` or `localhost:PORT`, and any POST whose `Origin`, if present, is not that same host or whose content type is not `application/json`. No CORS headers. Errors are `{"error": "text"}` with a 4xx or 5xx code. Static files come only from `ui/`.

| Method and path | Returns |
|---|---|
| `GET /api/courses` | `{"courses": [{"slug","title","summary","stages_total","stages_passed"}]}` |
| `GET /api/courses/{slug}` | `{"slug","title","summary","solution_dir","future","stages":[{"n","id","title","summary","status","attempts"}]}` |
| `POST /api/courses/{slug}/enroll` body `{"enrolled": true or false}` | Ticks or unticks the course. `{"enrolled": ...}`. Both course responses include `"enrolled"` |
| `GET /api/stats` | `{"streak","best_streak","days","passed","milestones","courses"}` for enrolled courses |
| `GET /api/courses/{slug}/stages/{id}` | `{"n","id","title","summary","status","attempts","lesson","reading":[{"title","url","where"}],"command","hint_available","hint_after":7,"solution_available","solution_after":10,"last_result"}`. `lesson` is Markdown, or null if not written. A locked stage returns 403. |
| `GET /api/courses/{slug}/stages/{id}/hint` | `{"hint": "Markdown"}` or 403 |
| `GET /api/courses/{slug}/stages/{id}/solution` | `{"files":[{"name","content"}]}` or 403 |
| `GET /api/catalog` | The course catalog, `{"schema", "hint_after", "solution_after", "stages_total", "courses": [...]}`. Each course has its details, its stages (no lessons) and `"trust"`: the number of reference stages and the deliberately broken solutions with the stage each one fails. No learner data. `cli/catalog.py` builds it, and the website is built from the same document |
| `GET /api/guide` | `{"guide": "Markdown"}`, the contents of `GUIDE.md` |
| `POST /api/courses/{slug}/open` body `{"with": "code" or "folder"}` | Opens the code folder in VS Code (if its `code` command exists) or in the file manager. `{"ok": true}` |
| `POST /api/courses/{slug}/start` body `{}` | Sets up the solution folder if there is none (`solutions/{slug}` in the Crux folder, or the recorded one), then returns the course object above |
| `POST /api/courses/{slug}/test` body `{"stage": "id"}` | `{"results":[result, ...],"regression":false,"unlocked":"next-id or null","stage": the stage object above}` |

`solution` returns the reference files listed for that stage in `course.json` (`solution_files`).

## 9. Lessons

Markdown limited to: `##` and `###` headings, paragraphs, `-` and `1.` lists, fenced code, inline code, bold, links, and simple tables. Sections in order: What you are building, The idea, Your task, How it is tested, Common mistakes, Explain it back. Untested next steps go in `future.md` in the course folder, not in a stage: the future scope, with what the tests cannot catch on the machine they were built on and where else the project could run. It is an intro paragraph and one `##` heading per idea; the site shows it as its own page, `#/c/{slug}/future`. The UI escapes all HTML. Reading links and hints live in `course.json`.

## Optional course details

`course.json` may also have `"added"` (ISO date and time; the website features the three newest), `"track"` (`"SDE"` or `"ML"`), `"level"` (`"Beginner"`, `"Intermediate"`, `"Advanced"`), `"hours"` on each part (estimated), `"language"` (for example `"Python"`), `"checked_against"` (names of the real tools the tests compare with) and `"parts"` (`[{"title", "from"}]`: a section title and the stage number where it starts). The catalogue, course and stage pages show them. `GET /api/courses` and `GET /api/courses/{slug}` include them, and the course object also has `"editor"`: whether VS Code's `code` command was found.

## Cruxie (the tutor)

Cruxie answers questions with the learner's own model. Python standard library only. Under `/api/v1/cruxie/`:

| Method and path | Does |
|---|---|
| `GET config` | `{"configured", "provider", "model", "base_url", "key_saved", "sees": {"lesson","tests","code","notes"}, "providers": [...]}`. The key is never returned |
| `POST config` | Saves `provider`, `model`, `base_url`, `api_key` (blank keeps the saved key) and `sees`. `{"clear": true}` deletes the setup and the key |
| `GET goal`, `POST goal` | `{"goal": {"text","set_at"} or null}`. `POST {"text": ""}` clears it |
| `POST chat` | Body `{"mode": "coach" or "guide", "course", "stage", "notes", "messages": [{"role","content"}]}`. Answers as server-sent events: `{"type":"context","items":[{"kind","text"}]}` (what was read), then `{"type":"delta","text"}` pieces, then `{"type":"done"}` or `{"type":"error","message"}` |

Rules the server enforces, so no prompt can get around them:

- The key is saved in `data/tutor.json` (owner-only permissions where the system supports it) and is sent only to the provider the learner chose, by the server. The page never sees it, and the page's CSP stays `connect-src 'self'`.
- The hint text is put in the model's prompt only when the stage's hint is unlocked (7 tries or passed), and the reference solution only when its solution is unlocked (10 tries or passed). Before that the model has nothing to leak.
- The learner's code and notes are sent only if the matching `sees` switch is on. Both are off by default. The lesson and the latest test result are on by default. Progress and the goal are always sent.
- A provider is one function in `llm.py` (`PROVIDERS`): `anthropic`, `openai`, `gemini` and `compatible` (any OpenAI-style address, such as Ollama or LM Studio).

## Build log, badge, review queue

- **Build log:** for a finished course, `{"payload": {"v":1,"course","title","stages":[{"id","passed_at","attempts"}]}, "hash"}`. The hash is SHA-256 of the payload as canonical JSON (sorted keys, no spaces). `GET /api/v1/buildlog/{course}` returns it with the badge as `svg`, or 409 while stages are open.
- **Badge:** an SVG with a 20 by 20 grid of dots. The dot sizes are a diagonal gradient roughened by bytes derived from the hash, so the same log always draws the same badge. The log is embedded in the SVG as `<metadata id="crux-buildlog">`.
- **Verify** redraws the dots from the hash and compares, recomputes the hash, checks the stages are in order and match the course's stage list. It is tamper-evident, not tamper-proof: Crux holds no secret, so anyone could write a log by hand. Say so wherever the badge is promoted.
- **Review queue:** a passed stage that took 7 or more failed tries is due for review 7 days after it was passed. `GET /api/v1/review` returns `{"due": [...], "upcoming": [...]}`. `POST /api/v1/review {"course","stage"}` marks a due stage done (saved in `data/review.json`).
- **Test trust:** the catalog's `trust.broken_versions` lists the deliberately wrong solutions and the stage each fails at; the app shows them on the course and stage pages.
