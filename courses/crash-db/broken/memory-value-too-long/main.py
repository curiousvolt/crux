"""Stage 1 mistake: values have no length limit."""
import re
import sys
from pathlib import Path

KEY = re.compile(r"[A-Za-z0-9_.-]{1,100}")
VALUE = re.compile(r"[!-~]([ -~]*[!-~])?")


def serve(folder):
    Path(folder).mkdir(parents=True, exist_ok=True)
    data = {}
    print("READY", flush=True)
    for line in sys.stdin:
        line = line.rstrip("\r\n")
        name, _, rest = line.partition(" ")
        if name == "SET":
            key, _, value = rest.partition(" ")
            if KEY.fullmatch(key) and VALUE.fullmatch(value):
                data[key] = value
                print("OK", flush=True)
                continue
        elif name == "GET" and KEY.fullmatch(rest):
            print("NONE" if rest not in data else f"VALUE {data[rest]}", flush=True)
            continue
        elif name == "DEL" and KEY.fullmatch(rest):
            data.pop(rest, None)
            print("OK", flush=True)
            continue
        print("ERR not a valid command here", flush=True)


if __name__ == "__main__":
    serve(sys.argv[2])
