"""Stage 9: the calls made by a whole design. These models are our own simple assumptions."""
from agent import loop, split_cache
from energy import load_json


def design_calls(design, shape):
    kind = design["topology"]
    prompt, answer = shape["prompt"], shape["answer_tokens"]

    def agent(start, final):
        return loop(**{**shape, "prompt": start, "answer_tokens": final})

    if kind == "single":
        return split_cache(agent(prompt, answer))
    agents = design["agents"]
    if kind == "parallel":
        calls = split_cache(agent(prompt, answer)) * agents
        return calls + [(prompt + agents * answer, 0, answer)]
    message = design["message"]
    if kind == "manager":
        manager, calls, context = [], [], prompt
        for _ in range(design["rounds"]):
            manager.append((context, agents * message))
            calls += split_cache(agent(prompt + message, answer)) * agents
            context += agents * message + agents * answer
        manager.append((context, answer))
        return split_cache(manager) + calls
    if kind == "debate":
        talk = agent(prompt, message)
        for _ in range(design["rounds"]):
            talk.append((talk[-1][0] + agents * message, message))
        return split_cache(talk) * agents + [(prompt + agents * message, 0, answer)]
    raise SystemExit(f"Unknown topology: {kind}")


def run_design(args):
    design = load_json(args[0])
    for call in design_calls(design, design["shape"]):
        print(*call)
