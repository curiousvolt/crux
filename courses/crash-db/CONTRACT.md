# Crash-proof database course: contract

Platform rules are in the root `CONTRACT.md` (sections 2 and 4 to 9). This file replaces its section 3 for this course.

**What the learner ends with:** a key-value database that keeps every confirmed write through crashes and power cuts, then three copies of it that agree through Raft and keep working when one dies.

**Reader:** knows basic Python, has not built a database or a distributed system. Python standard library only, and no `sqlite3`, `dbm` or `shelve`.

## Part 1: one machine, `serve DIR` (stages 1 to 6)

`python main.py serve DIR` creates DIR if needed, recovers what is in it, prints `READY`, then reads one command per line from standard input and prints exactly one line for each, flushed at once. End of input: exit code 0.

Keys: 1 to 100 characters from `A-Z a-z 0-9 _ . -`. Values: 1 to 1000 printable ASCII characters, may contain spaces inside, never at the ends. A value is everything after the key.

| # | id | Adds | Rules |
|---|---|---|---|
| 1 | `memory` | `SET key value`, `GET key`, `DEL key` | Answers: `OK` for SET and DEL (also when the key is missing), `VALUE v` or `NONE` for GET. Anything else, including missing parts, answers `ERR` plus any text, changes nothing, and the program keeps running. DIR may stay empty. |
| 2 | `log` | Data survives | After `OK`, the write survives an immediate kill. Changes are added to the end of `DIR/wal.log`, one record per SET or DEL; its layout is free. Each change reaches the file before `OK`, and the file only grows. |
| 3 | `damage` | Damaged log | If `wal.log` is cut at any byte, or one byte in it changes, the program still starts. Its content is then exactly what it was after the first j changes, where j is the number of undamaged records before the damage (one more is accepted). Nothing after the damage is used. New writes after such a start survive the next restart. |
| 4 | `sync` | Power cuts | Data is on disk (`os.fsync`) before `OK`. A power cut removes everything in a file after its last synced size. Count of disk syncs per SET, measured as the difference between 50 SETs and 1 SET, at most 1. |
| 5 | `atomic` | `BEGIN`, `COMMIT`, `ROLLBACK` | A COMMIT costs at most 3 disk syncs, for 3 changes and for 30. Inside a transaction SET and DEL answer `OK` but are not visible after a crash until COMMIT answers `OK`; GET sees the transaction's own changes. After any crash, cut or damage, all or none of a transaction is there. BEGIN inside a transaction, and COMMIT or ROLLBACK outside one, answer `ERR` and change nothing. End of input inside a transaction drops it. |
| 6 | `compact` | `COMPACT` | Rewrites storage so that old versions take no space: afterwards all files in DIR together are at most 4 times the live keys and values plus 4096 bytes (tests use values of 20 characters or more). A crash or power cut at any step of it loses nothing, leftover files do no harm, and writing works afterwards. `ERR` inside a transaction. `wal.log` may shrink only here (and when dropping a damaged tail); other files are allowed from this stage on. The program also compacts on its own. Decision, for 600 SETs to 40 keys and 3,200 to 400 keys: the folder is at most 5 times the live records plus 8 KB at its largest synced moment, and the program writes at most 2.5 times the records sent. |

Every earlier rule stays true in later stages. In stages 3 and 5 the test damages only `wal.log`, and only when COMPACT was not used.

## Part 2: several machines, `node ID IDS DIR` (stages 7 to 14)

`python main.py node 1 1,2,3 DIR` runs one member of a cluster of 3 or 5. It has no clock and no network of its own: everything arrives on standard input as one JSON object per line, and everything it does goes to standard output as JSON lines. This makes every run repeatable. It prints `{"type": "ready"}` first. After each input line it prints zero or more results and then `{"type": "done"}`, flushed.

Input:

- `{"type": "tick"}`: one unit of time has passed.
- `{"type": "message", "from": 2, "body": {...}}`: a message from another member. Messages can be lost, late, repeated or out of order.
- `{"type": "client", "id": "r7", "client": "c1", "seq": 3, "op": "SET", "key": "a", "value": "1"}`: a request. `id` names this try; `client` and `seq` name the request (stage 13).
- `{"type": "status"}`

Output:

- `{"type": "send", "to": 2, "body": {...}}`
- `{"type": "reply", "id": "r7", "ok": true, "value": null}`, or when this member is not the leader `{"type": "reply", "id": "r7", "ok": false, "leader": 2}` (`null` if unknown). `ok` false means "try again, perhaps elsewhere"; it does not promise that the request never happens.
- `{"type": "status", "id": 1, "role": "follower", "term": 4, "leader": 2, "last_index": 9, "commit": 8}`. Role is `follower`, `candidate` or `leader`. `leader` is the known leader of the current term or `null`.

Message bodies, named after Figure 2 of the Raft paper:

- `{"kind": "vote_request", "term", "candidate", "last_index", "last_term"}`
- `{"kind": "vote_reply", "term", "granted"}`
- `{"kind": "append_request", "term", "leader", "prev_index", "prev_term", "entries", "commit"}`
- `{"kind": "append_reply", "term", "ok", "match"}`: `match` is `prev_index + len(entries)` when ok, else 0.

`term` in every message is the sender's own term when it sends, after any update caused by the message it is answering.

An entry is `{"term": 3, "command": {"client", "seq", "op", "key", "value"}}`. Indexes start at 1; before the first entry, index and term are 0. `value` is `null` for GET and DEL.

Network: a message takes 1 to 4 ticks and about one in ten is lost. In stage 7 the leader sends every 3 ticks, so a healthy leader can be silent for 9 ticks (one heartbeat lost, the next one slow).

Time: the waiting time before an election is the learner's choice, longer than 9 ticks and at most 60, chosen again each time it is reset. It is reset by starting an election, granting a vote, or a valid append_request of the current term. A leader sends append_requests to all others at once when elected, at once when a client request arrives, and on a schedule that is the learner's choice. After a failed append_reply of its term it goes back for that member and sends again at once, with the first entries after prev_index or with none; how far it goes back is the learner's choice. A new leader adds no empty entry.

| # | id | Adds |
|---|---|---|
| 7 | `timeout` | Starts as follower in term 0. After its waiting time without a leader it becomes candidate: term + 1, votes for itself, sends vote_request to each other member. Still no result after another timeout: again with a new term. `status` works. Client requests are answered `ok` false. The only `message` lines are heartbeats, which restart the wait. Decision: 200 silences of 9 ticks start no election, and 2,000 played failures leave the cluster without a leader for at most 30 ticks on average. |
| 8 | `vote` | Answers every vote_request. Grants only if the term is current, it has not voted for someone else in this term, and the candidate's log is at least as up to date (higher last term, or same last term and at least as long). Any message with a higher term makes it a follower in that term. A repeated request from the same candidate is granted again. The log is still empty in this stage, so the log rule can only be tested from stage 10 on. |
| 9 | `leader` | Votes from a majority (counting itself, each voter once, current term only) make it leader. It sends empty append_requests as above. A valid append_request makes a candidate or follower follow that leader; one with an old term is answered ok false. Three members elect one leader, and a new one when it disappears. Never two leaders in one term. Decision, for 5,000 idle ticks on the network above: at most 60 append_requests to a follower in 100 ticks, at most 5 needless elections, and the limit of stage 7. |
| 10 | `replicate` | The leader adds each client request to its log and sends it. A follower accepts only if it has `prev_index` with `prev_term`; it removes its own entries only from the first real conflict, then adds missing ones. Late or repeated messages never remove matching entries. The leader tracks what each member has. `last_index` shows it. A follower's conflicting entries are replaced when the leader's entries reach them; extra entries after the leader's last one stay until a conflicting entry arrives. The leader does not answer clients in this stage, and an answer is not an error. Decision, for a member 5 and 500 entries behind in a log of 600: at most 20 append_requests, carrying at most 4 entries for each missing one. |
| 11 | `commit` | An entry is committed when a majority has it **and** it is of the leader's current term; earlier entries are committed with it. Followers learn `commit` from the leader, never beyond the entries they know to match. Committed commands are applied in order, once each. The leader answers a request only after applying it. A leader that steps down may answer its waiting requests `ok` false or not at all. Operations: SET and DEL give value null, GET gives the value or null, ADD adds a whole number (value is text such as `"5"`, a missing key counts as 0) and gives the new number as text. GET goes through the log like the others. |
| 12 | `restart` | Term, vote and log are synced in DIR before any output that depends on them. After a kill or power cut at any moment a restarted member continues correctly. It starts as follower with commit 0 and learns commit again. |
| 13 | `once` | A client numbers its requests with `seq` (1, 2, 3 and so on) and has one open at a time, but may send the same one again to any member. Requests older than the client's latest are never sent. Each request takes effect once; a repeat of the client's latest request gets the first answer again. This holds after leader changes and restarts. |
| 14 | `chaos` | Nothing new to write: clusters of 3 and 5 under lost, late, repeated and reordered messages, splits, kills and power cuts. Every answered request must fit one single order that respects real time (linearizable), no confirmed write is lost, and the cluster works again once the trouble ends. |

Before stage 13, tests never repeat a request. Tests never use ADD on a value that is not a whole number. Not in the course: shrinking the Raft log with snapshots, and changing the members. Lessons must say so.

## How tests cause trouble

Tests start the program with `tests/faults` on `PYTHONPATH`. Its `sitecustomize.py` records each `os.fsync` and can stop the program at an exact disk step. A test acts out a power cut by killing the program and cutting each file back to its last synced size (0 if it was never synced). Not covered: the loss of a file name after a rename or creation, which Python cannot sync on Windows. Lessons must say so.
