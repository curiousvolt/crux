"""Stage 10: when a server starts a batch."""
from bisect import bisect_right

from compare import read_table
from energy import load_json

AHEAD = 5  # seconds of traffic that a batch should hold
PATIENCE = 8  # seconds: start anyway when the oldest has waited this long


def batch_seconds(count, table, service):
    """A batch runs at the next size in the table. Every step writes one token for each place in the batch."""
    size = min(b for b in table if b >= count)
    return service["answer_tokens"] * size * table[size] / service["watts"]


def pace(arrivals, seen):
    """Requests a second, judged by the last ten that have arrived."""
    recent = arrivals[max(0, seen - 10):seen]
    time = recent[-1] - recent[0]
    return (len(recent) - 1) / time if time else 0


def serve(arrivals, table, service):
    """(start, count) for each batch. Looks only at requests that have arrived by the start."""
    batches, first, free = [], 0, 0.0
    while first < len(arrivals):
        last = arrivals[first] + PATIENCE
        start = max(free, arrivals[first])
        while start < last:
            seen = bisect_right(arrivals, start)
            if seen - first >= min(max(table), AHEAD * pace(arrivals, seen)):
                break
            start = min(last, arrivals[seen] if seen < len(arrivals) else last)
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
