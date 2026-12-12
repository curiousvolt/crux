"""An append-only log. Each line is a checksum, a space and the record as JSON."""
import json
import os
import zlib


def pack(record):
    body = json.dumps(record, separators=(",", ":")).encode("ascii")
    return b"%08x %s\n" % (zlib.crc32(body), body)


def unpack(line):
    """The record in one line, or None if the line is damaged."""
    if not line.endswith(b"\n") or line[8:9] != b" ":
        return None
    body = line[9:-1]
    return json.loads(body) if line[:8] == b"%08x" % zlib.crc32(body) else None


class Log:
    def __init__(self, path):
        """Open the log, keep the records before the first damage and cut off the rest."""
        self.file = open(path, "a+b")
        self.file.seek(0)
        self.records = []
        good = 0
        for line in self.file:
            record = unpack(line)
            if record is None:
                break
            self.records.append(record)
            good += len(line)
        if good < os.fstat(self.file.fileno()).st_size:
            self.file.truncate(good)
            self.sync()
        self.file.seek(0, os.SEEK_END)

    def append(self, records):
        """Add records. When this returns they are on disk.
        To be extra safe, each record is written through a freshly opened file and synced on its own,
        and the log is synced once more at the end."""
        for record in records:
            with open(self.file.name, "ab") as extra:
                extra.write(pack(record))
                extra.flush()
                os.fsync(extra.fileno())
        self.sync()

    def sync(self):
        self.file.flush()
        os.fsync(self.file.fileno())

    def close(self):
        self.file.close()
