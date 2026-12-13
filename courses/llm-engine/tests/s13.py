"""Stage 13: chat (`chat MODEL N`), keeping the conversation in the cache, compared live with llama.cpp."""
import importlib.util
import struct
import sys
from pathlib import Path


def _load_kit():
    name = "llm_kit"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parent / "kit.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


kit = _load_kit()
G = kit.G
from crux_test import Fail  # noqa: E402


CONVERSATIONS = [
    ["My name is Ada and I like tea.", "What is my name?", "And what do I like to drink?"],
    ["Give me a word that rhymes with cat.", "Now one that rhymes with dog.", "Use both words in one sentence."],
    ["What is 7 plus 5?", "Multiply that by 2.", "Is the result even or odd?"],
]
N = 40


def turn_text(msg, first):
    t = "" if first else "<|im_end|>\n"
    return t + f"<|im_start|>user\n{msg}<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"


def run(ctx):
    llm = kit.compile_main(ctx)
    model = kit.model_path()
    convo = ctx.rng.choice(CONVERSATIONS)
    stdin = "".join(m + "\n" for m in convo).encode()
    out = llm.run(["chat", model, N], stdin=stdin, timeout=240).lines()
    if len(out) != 3 * len(convo):
        raise Fail(f"`llm.exe chat MODEL {N}` with {len(convo)} messages should print 3 lines per message "
                   "(prefill, ids, reply).", f"{3 * len(convo)} lines", kit.clip("\n".join(out), 1500))
    history = []
    with kit.LlamaServer(threads=min(8, kit.physical_cores())) as server:
        for k, msg in enumerate(convo):
            pre, ids_line, reply = out[3 * k:3 * k + 3]
            shown = f"chat turn {k + 1} (the user says {msg!r})"
            new = server.post("/tokenize", {"content": turn_text(msg, k == 0), "parse_special": True})["tokens"]
            if pre != f"prefill {len(new)}":
                raise Fail(f"{shown}: the first line should say how many new tokens this turn put through the model."
                           " Earlier turns are already in the cache and must not be counted or run again.",
                           f"prefill {len(new)}", pre)
            try:
                ours = [int(x) for x in ids_line.split()]
            except ValueError:
                raise Fail(f"{shown}: the second line should be the reply's token ids.", None, ids_line) from None
            history += new
            theirs = server.greedy(history, N)
            kit.compare_greedy(ours, theirs, shown + ", with the whole conversation so far as history", kit.decode)
            text = kit.decode(ours)
            want = "reply " + text.replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")
            if reply.rstrip() != want.rstrip():
                raise Fail(f"{shown}: the third line should be `reply ` and the text of the reply ids, with \\, "
                           "newlines, carriage returns and tabs escaped.", kit.clip(want, 600), kit.clip(reply, 600))
            history += ours
