"""Stages 1 to 6: a key-value store on one machine."""
import os
import re
import sys
from pathlib import Path

from wal import Log, pack, unpack

KEY = re.compile(r"[A-Za-z0-9_.-]{1,100}")
VALUE = re.compile(r"[!-~]([ -~]{0,998}[!-~])?")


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
        self.journal = folder / "wal.journal"
        for changes in self.log.records:
            self.apply(changes)
        if self.journal.exists():
            # a commit that was on disk in the journal but may not have reached the log: apply it again.
            # Applying the same changes twice gives the same data, so this is safe.
            changes = unpack(self.journal.read_bytes())
            if changes is not None:
                self.log.append([changes])
                self.apply(changes)
            self.journal.unlink(missing_ok=True)
        self.log.records = None

    def apply(self, changes):
        for key, value in changes:
            if value is None:
                self.data.pop(key, None)
            else:
                self.data[key] = value

    def change(self, key, value):
        if self.open_changes is not None:
            self.open_changes[key] = value
            return
        # a change outside a transaction is one append to the log, one sync
        self.log.append([[[key, value]]])
        self.apply([[key, value]])
        self.maybe_compact()

    def save(self, changes):
        # 1. the changes go to the journal and are synced; 2. they are appended to the log and synced;
        # 3. the journal is deleted. Deleting it is the moment the commit is complete.
        with open(self.journal, "wb") as file:
            file.write(pack(changes))
            file.flush()
            os.fsync(file.fileno())
        self.log.append([changes])
        self.journal.unlink(missing_ok=True)
        self.apply(changes)
        self.maybe_compact()

    def maybe_compact(self):
        # compact on our own once the log is 3 times the live data (a small log is left alone)
        if os.path.getsize(self.path) > max(8192, 3 * sum(len(key) + len(value) for key, value in self.data.items()) + 4096):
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
