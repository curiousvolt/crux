"""Stages 7 and 8: the calls one agent makes, what the cache saves, and which old steps to clear."""
from energy import context_reads, load_json, read_rows


def loop(prompt, steps, step_tokens, tool_tokens, answer_tokens):
    """(prompt, completion) for each call of an agent that keeps its whole history."""
    calls = []
    for _ in range(steps):
        calls.append((prompt, step_tokens))
        prompt += step_tokens + tool_tokens
    calls.append((prompt, answer_tokens))
    return calls


def split_cache(calls):
    """(new, hit, completion) for one growing conversation."""
    result, previous = [], 0
    for prompt, completion in calls:
        result.append((prompt - previous, previous, completion))
        previous = prompt
    return result


def history(rates, shape, after=15, factor=2):
    """For each call, the steps whose text is sent. Everything older than the last `after` steps is carried until it
    has cost `factor` times what one clearing costs, which is reading the last `after` steps as new."""
    size = shape["step_tokens"] + shape["tool_tokens"]
    carry = size * (rates["eP_hit"] + rates["eKV"] * shape["step_tokens"])  # one old step in one call
    clearing = after * size * rates["eP_new"]
    kept, plan, spent = [], [[]], 0
    for step in range(shape["steps"]):
        kept = kept + [step]
        spent += carry * max(0, len(kept) - after)
        if spent >= factor * clearing:
            kept, spent = kept[-after:], 0
        plan.append(kept)
    return plan


def energy(rates, calls):
    """Prefill, decode and context joules of (new, hit, completion) calls."""
    prefill = sum(rates["eP_new"] * new + rates["eP_hit"] * hit for new, hit, _ in calls)
    decode = sum(rates["eC"] * completion for _, _, completion in calls)
    context = sum(rates["eKV"] * context_reads(new + hit, completion) for new, hit, completion in calls)
    return prefill, decode, context


def run_loop(args):
    for prompt, completion in loop(**load_json(args[0])):
        print(prompt, completion)


def run_cache(args):
    for call in split_cache(loop(**load_json(args[0]))):
        print(*call)


def run_history(args):
    for kept in history(load_json(args[0]), load_json(args[1])):
        print(*kept or ["none"])


def run_cache_energy(args):
    parts = energy(load_json(args[0]), read_rows(args[1]))
    for name, value in zip(("prefill", "decode", "context"), parts):
        print(name, value)
    print("total", sum(parts))
