"""Stages 2 to 4: context reads, and the energy of one call and of a task."""
import json


def context_reads(prompt, completion):
    return prompt * completion + completion * completion / 2


def run_context(args):
    prompt, completion = int(args[0]), int(args[1])
    print("exact", sum(prompt + j - 1 for j in range(1, completion + 1)))
    print("formula", context_reads(prompt, completion))


def load_json(path):
    with open(path, encoding="utf-8") as file:
        return json.load(file)


def read_rows(path):
    """Lines of whole numbers, as lists."""
    with open(path, encoding="utf-8") as file:
        return [[int(x) for x in line.split()] for line in file if line.strip()]


def run_call(args):
    c = load_json(args[0])
    prompt, completion = int(args[1]), int(args[2])
    prefill = c["eP"] * prompt
    decode = c["eC"] * completion
    context = c["eKV"] * context_reads(prompt, completion)
    print("prefill", prefill)
    print("decode", decode)
    print("context", context)
    print("total", prefill + decode + context)


def run_task(args):
    c = load_json(args[0])
    calls = read_rows(args[1])
    prompt = sum(p for p, _ in calls)
    completion = sum(w for _, w in calls)
    # Call by call: multiplying the totals would pair one call's writing with another call's prompt.
    reads = sum(context_reads(p, w) for p, w in calls)
    print("calls", len(calls))
    print("prompt", prompt)
    print("completion", completion)
    print("reads", reads)
    print("total", c["eP"] * prompt + c["eC"] * completion + c["eKV"] * reads)
