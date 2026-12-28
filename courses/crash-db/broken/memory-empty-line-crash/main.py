"""Stage 1 mistake: an empty line is not checked, so splitting it crashes the program."""
import re
import sys
from pathlib import Path

KEY = re.compile(r"[A-Za-z0-9_.-]{1,100}")
VALUE = re.compile(r"[!-~]([ -~]{0,998}[!-~])?")


def serve(folder):
    Path(folder).mkdir(parents=True, exist_ok=True)
    data = {}
    print("READY", flush=True)
    for line in sys.stdin:
        line = line.rstrip("\r\n")
        kind = line[0]  # the first letter is looked at before anything else
        name, *rest = line.split(" ", 1)
        if name == "SET":
            parts = rest[0].split(" ", 1) if rest else []
            if len(parts) == 2 and KEY.fullmatch(parts[0]) and VALUE.fullmatch(parts[1]):
                key, value = parts
                data[key] = value
                print("OK", flush=True)
                continue
        elif name == "GET" and len(rest) == 1 and KEY.fullmatch(rest[0]):
            print("NONE" if rest[0] not in data else f"VALUE {data[rest[0]]}", flush=True)
            continue
        elif name == "DEL" and len(rest) == 1 and KEY.fullmatch(rest[0]):
            data.pop(rest[0], None)
            print("OK", flush=True)
            continue
        print("ERR not a valid command here", flush=True)


if __name__ == "__main__":
    serve(sys.argv[2])
