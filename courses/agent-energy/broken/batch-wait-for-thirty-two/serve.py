"""Stage 10: when a server starts a batch."""
from bisect import bisect_right

from compare import read_table
from energy import load_json

ENOUGH = 32  # requests: start at once when this many wait
PATIENCE = 60  # seconds: start anyway when the oldest has waited this long


def batch_seconds(count, table, service):
    """A batch runs at the next size in the table. Every step writes one token for each place in the batch."""
    size = min(b for b in table if b >= count)
    return service["answer_tokens"] * size * table[size] / service["watts"]


def serve(arrivals, table, service):
    """(start, count) for each batch. Looks only at requests that have arrived by the start."""
    batches, first, free = [], 0, 0.0
    while first < len(arrivals):
        start = max(free, arrivals[first] + PATIENCE)
        if first + ENOUGH <= len(arrivals):
            start = min(start, max(free, arrivals[first + ENOUGH - 1]))
        count = min(bisect_right(arrivals, start) - first, max(table))
        batches.append((start, count))
        free = start + batch_seconds(count, table, service)
        first += count
    return batches


def run_serve(args):
    with open(args[2], encoding="utf-8") as file:
        arrivals = [float(line) for line in file if line.strip()]
    for start, count in serve(arrivals, read_table(args[1]), load_json(args[0])):
        print(start, count)
