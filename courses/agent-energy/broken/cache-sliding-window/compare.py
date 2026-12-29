"""Stages 10 and 11: batching, and ranking designs."""
from agent import energy
from designs import design_calls
from energy import load_json, read_rows


def read_table(path):
    with open(path, encoding="utf-8") as file:
        rows = [line.split() for line in file if line.strip()]
    return {int(size): float(joules) for size, joules in rows}


def batched_energy(rates, table, size, calls):
    if size not in table:
        raise SystemExit(f"Batch size {size} is not in the table.")
    prefill, decode, context = energy(rates, calls)
    return prefill, decode * table[size] / table[1], context


def run_batch(args):
    parts = batched_energy(load_json(args[0]), read_table(args[1]), int(args[2]), read_rows(args[3]))
    total = sum(parts)
    names = ("prefill", "decode", "context")
    for name, value in zip(names, parts):
        print(name, value)
    print("total", total)
    for name, value in zip(names, parts):
        print(name + "_share", value / total * 100 if total else 0)


def run_compare(args):
    rates, table, plan = load_json(args[0]), read_table(args[1]), load_json(args[2])
    rows = []
    for design in plan["designs"]:
        calls = design_calls(design, plan["shape"])
        joules = sum(batched_energy(rates, table, plan["batch"], calls))
        rows.append((joules, design["name"], len(calls), sum(map(sum, calls))))
    rows.sort()
    for joules, name, count, tokens in rows:
        print(name, count, tokens, joules, joules / 3600, joules / rows[0][0])
