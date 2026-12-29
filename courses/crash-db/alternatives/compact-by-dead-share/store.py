"""Stages 1 to 6: a key-value store on one machine."""
import os
import re
import sys
from pathlib import Path

from wal import Log, pack

KEY = re.compile(r"[A-Za-z0-9_.-]{1,100}")
VALUE = re.compile(r"[!-~]([ -~]{0,998}[!-~])?")


DEAD_SHARE = 0.6   # compact when this share of the log is old versions
SMALL_LOG = 8192   # bytes; a log below this is left alone


class Store:
    """A log record is a list of changes [key, value]; value None means deleted."""

    def __init__(self, folder):
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / "wal.log"
        self.new_path = folder / "wal.new"
        self.new_path.unlink(missing_ok=True)  # left over from an unfinished COMPACT
        self.log = Log(self.path)
        self.data = {}
        self.open_changes = None  # a dict while a transaction is open
        for changes in self.log.records:
            self.apply(changes)
        self.log.records = None
        self.live_size = sum(self.record_size(key, value) for key, value in self.data.items())

    def record_size(self, key, value):
        return len(pack([[key, value]]))

    def apply(self, changes):
        for key, value in changes:
            if value is None:
                self.data.pop(key, None)
            else:
                self.data[key] = value

    def change(self, key, value):
        if self.open_changes is not None:
            self.open_changes[key] = value
        else:
            self.save([[key, value]])

    def save(self, changes):
        self.log.append([changes])
        for key, value in dict(changes).items():  # keep the live size up to date without reading the data again
            self.live_size -= self.record_size(key, self.data[key]) if key in self.data else 0
            self.live_size += self.record_size(key, value) if value is not None else 0
        self.apply(changes)
        size = os.path.getsize(self.path)
        if size > SMALL_LOG and size - self.live_size > DEAD_SHARE * size:
            self.compact()

    def get(self, key):
        if self.open_changes is not None and key in self.open_changes:
            return self.open_changes[key]
        return self.data.get(key)

    def commit(self):
        changes = [list(change) for change in self.open_changes.items()]
        self.open_changes = None
        if changes:
            self.save(changes)

    def compact(self):
        """Write the live data to a new log, then swap it in with one step."""
        new = Log(self.new_path)
        new.append([[[key, value]] for key, value in self.data.items()])
        new.close()
        self.log.close()
        os.replace(self.new_path, self.path)
        self.log = Log(self.path)
        self.log.records = None
        self.live_size = os.path.getsize(self.path)


def answer(store, line):
    name, _, rest = line.partition(" ")
    if name == "SET":
        key, _, value = rest.partition(" ")
        if KEY.fullmatch(key) and VALUE.fullmatch(value):
            store.change(key, value)
            return "OK"
    elif name in ("GET", "DEL") and KEY.fullmatch(rest):
        if name == "DEL":
            store.change(rest, None)
            return "OK"
        value = store.get(rest)
        return "NONE" if value is None else f"VALUE {value}"
    elif line == "BEGIN" and store.open_changes is None:
        store.open_changes = {}
        return "OK"
    elif line == "COMMIT" and store.open_changes is not None:
        store.commit()
        return "OK"
    elif line == "ROLLBACK" and store.open_changes is not None:
        store.open_changes = None
        return "OK"
    elif line == "COMPACT" and store.open_changes is None:
        store.compact()
        return "OK"
    return "ERR not a valid command here"


def serve(folder):
    store = Store(folder)
    print("READY", flush=True)
    for line in sys.stdin:
        print(answer(store, line.rstrip("\r\n")), flush=True)
