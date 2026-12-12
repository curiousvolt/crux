"""Run three members of your database for real and talk to them. Useful from stage 9 on.

    python cluster.py

Type: set KEY VALUE, get KEY, del KEY, add KEY NUMBER, status, kill N, start N, quit
This file is given to you. Crux's tests do not use it.
"""
import json
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

IDS = [1, 2, 3]
TICK = 0.02  # seconds
DATA = Path(".data")  # Crux ignores folders that start with a dot
members = {}  # id -> process
inbox = queue.Queue()  # what the members print


def start(n):
    DATA.mkdir(exist_ok=True)
    process = subprocess.Popen([sys.executable, "main.py", "node", str(n), ",".join(map(str, IDS)), str(DATA / f"n{n}")],
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
    members[n] = process

    def read():
        for line in process.stdout:
            inbox.put((n, json.loads(line)))
    threading.Thread(target=read, daemon=True).start()


def give(n, event):
    try:
        members[n].stdin.write(json.dumps(event) + "\n")
        members[n].stdin.flush()
    except (KeyError, OSError):
        pass  # this member is down, so the message is lost


def run_for(seconds, wanted=None):
    """Move time and messages. Stop early when a reply with the wanted id arrives."""
    end = time.monotonic() + seconds
    next_tick = time.monotonic()
    while time.monotonic() < end:
        if time.monotonic() >= next_tick:
            next_tick += TICK
            for n in list(members):
                give(n, {"type": "tick"})
        try:
            n, item = inbox.get(timeout=0.005)
        except queue.Empty:
            continue
        if item["type"] == "send":
            give(item["to"], {"type": "message", "from": n, "body": item["body"]})
        elif item["type"] == "reply" and item["id"] == wanted:
            return item
        elif item["type"] == "status" and wanted is None:
            print(f"  member {n}: {item['role']}, term {item['term']}, entries {item['last_index']}, committed {item['commit']}")
    return None


def ask(op, key, value, client, seq):
    for attempt in range(30):
        n = IDS[attempt % len(IDS)]
        name = f"{client}-{seq}-{attempt}"
        give(n, {"type": "client", "id": name, "client": client, "seq": seq, "op": op, "key": key, "value": value})
        reply = run_for(0.3, name)
        if reply and reply["ok"]:
            return f"  {reply['value'] if reply['value'] is not None else ('(nothing)' if op == 'GET' else 'OK')}   (answered by member {n})"
    return "  No answer. Is a majority of the members running?"


def main():
    typed = queue.Queue()

    def read_keys():
        for line in sys.stdin:
            typed.put(line.split(None, 2))
        typed.put(["quit"])
    for n in IDS:
        start(n)
    threading.Thread(target=read_keys, daemon=True).start()
    print(__doc__.split("\n\n")[2].split("\n")[0])
    client, seq = f"c{time.time_ns()}", 0
    while True:
        run_for(0.05, wanted="nothing")
        if typed.empty():
            continue
        words = typed.get()
        name, rest = (words[0].lower(), words[1:]) if words else ("", [])
        if name == "quit":
            break
        if name == "status":
            for n in list(members):
                give(n, {"type": "status"})
            run_for(0.2)
        elif name in ("kill", "start") and rest and rest[0].isdigit() and int(rest[0]) in IDS:
            n = int(rest[0])
            if name == "kill" and n in members:
                members.pop(n).kill()
            elif name == "start" and n not in members:
                start(n)
            print(f"  members running: {sorted(members)}")
        elif (name in ("get", "del") and len(rest) == 1) or (name in ("set", "add") and len(rest) == 2):
            seq += 1
            print(ask(name.upper(), rest[0], rest[1].strip() if len(rest) == 2 else None, client, seq))
        elif name:
            print("  set KEY VALUE, get KEY, del KEY, add KEY NUMBER, status, kill N, start N, quit")
    for process in members.values():
        process.kill()


if __name__ == "__main__":
    main()
