"""The yardstick for stage 4: SQLite behind the same `serve DIR` protocol as the learner's program.

SQLite (sqlite.org) is the most widely deployed database. Here it runs in WAL mode with synchronous=FULL,
its safest setting: each SET or DEL is its own transaction and is synced to disk before OK, which is the
same promise stage 4 asks of the learner. Same language (Python), same pipe, same commands.
"""
import sqlite3
import sys
from pathlib import Path


def main():
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(folder / "kv.sqlite", isolation_level=None)  # autocommit: one transaction per statement
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=FULL")
    db.execute("CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT NOT NULL)")
    print("READY", flush=True)
    for line in sys.stdin:
        parts = line.rstrip("\n").split(" ", 2)
        if parts[0] == "SET" and len(parts) == 3:
            db.execute("INSERT INTO kv VALUES (?, ?) ON CONFLICT(k) DO UPDATE SET v = excluded.v", (parts[1], parts[2]))
            print("OK", flush=True)
        elif parts[0] == "DEL" and len(parts) == 2:
            db.execute("DELETE FROM kv WHERE k = ?", (parts[1],))
            print("OK", flush=True)
        elif parts[0] == "GET" and len(parts) == 2:
            row = db.execute("SELECT v FROM kv WHERE k = ?", (parts[1],)).fetchone()
            print("NONE" if row is None else "VALUE " + row[0], flush=True)
        else:
            print("ERR unknown command", flush=True)


if __name__ == "__main__":
    main()
