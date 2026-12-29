"""A key-value database that survives crashes, alone or as a cluster."""
import sys

from raft import run_node
from store import serve

if __name__ == "__main__":
    name, *args = sys.argv[1:]
    if name == "serve":
        serve(*args)
    elif name == "node":
        run_node(*args)
    else:
        sys.exit(f"Unknown command: {name}")
