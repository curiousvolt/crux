"""Stage 13: chat (`chat MODEL N`), keeping the conversation in the cache, compared live with llama.cpp.

The decision is what to forget when the window is full. The costs pull against each other: how long somebody waits
while old text is read again, how much of the chat is still there, and whether the cache says the same as the text."""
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
    decide_room(ctx, llm)


# ------------------------------------------------------------------ the decision: what to forget when the window is full

WINDOW = 4096
WAIT_LIMIT = 2700     # tokens read before an answer starts: 30 seconds at 90 tokens a second
KEEP_AT_LEAST = 1000  # tokens of the chat that must still be there when an answer starts
CHATS = [("short messages", 3000, (15, 30), (5, 50), 64), ("long messages", 300, (150, 300), (50, 500), 512)]

ROOM_BODY = r"""
// stdin, for each chat: WINDOW N TURNS, then for each turn the tokens of the message and of the reply. Plays the chat
// with make_room and prints `forget rerun` for each turn, or -1 when the answer of make_room cannot work.
int main() {
    int window, n, count;
    while (std::cin >> window >> n >> count) {
        std::vector<int> turns;
        for (int t = 0; t < count; ++t) {
            int message, reply;
            std::cin >> message >> reply;
            const llm::Room room = llm::make_room(turns, message + n, window);
            std::printf("%d %d ", room.forget, (int)room.rerun);
            if (room.forget < 0 || room.forget > (int)turns.size()) { std::printf("-1"); return 0; }
            turns.erase(turns.begin(), turns.begin() + room.forget);
            turns.push_back(message + reply);
        }
        std::printf("\n");
        std::fflush(stdout);
    }
    return 0;
}
"""


def play(ctx, chats):
    """What make_room answered: for each (window, n, [(message, reply)]) a list of (forget, rerun)."""
    text = "\n".join(f"{w} {n} {len(turns)} " + " ".join(f"{m} {r}" for m, r in turns) for w, n, turns in chats) + "\n"
    lines = kit.run_harness(ctx, ROOM_BODY, text, "make_room and Room")
    out = []
    for line in lines:
        v = [int(x) for x in line.split()]
        if v[-1] == -1:
            raise Fail("make_room must forget at least 0 turns and at most as many as there are.", "0 or more",
                       f"forget = {v[-3]}")
        out.append(list(zip(v[::2], v[1::2])))
    return out


def follow(chat, answers):
    """Checks the rules, and yields for each turn: (tokens kept before the message, tokens read, window was full,
    cache is as if only the kept text had ever been read)."""
    window, n, turns = chat
    kept, clean = [], True
    for (message, reply), (forget, rerun) in zip(turns, answers):
        total, need = sum(kept), message + n
        if total + need <= window and forget:
            raise Fail(f"The chat holds {total} tokens and needs {need} more. They fit in the window of {window}, but "
                       f"make_room forgets {forget} turns. Forget nothing while everything fits.", "forget = 0",
                       f"forget = {forget}")
        gone, kept = kept[:forget], kept[forget:]
        if sum(kept) + need > window:
            raise Fail(f"make_room forgets {forget} turns. {sum(kept)} tokens stay and {need} are needed, more than the "
                       f"window of {window}.", f"at most {window} tokens", f"{sum(kept) + need} tokens")
        read = message + (sum(kept) if forget and rerun else 0)
        if forget:
            clean = bool(rerun) or not kept
        yield sum(kept), read, bool(gone), clean
        kept.append(message + reply)


def decide_room(ctx, llm):
    rng = ctx.rng
    # Right first: `chat --ctx` on a model with one layer. There a key depends on its own token and position alone, so
    # every design must answer as if only the text that was kept had ever been read.
    model = kit.tiny_model(ctx, 1)
    ids = lambda text: [int(x) for x in llm.run(["tokenize", model], stdin=text.encode()).text().split()]  # noqa: E731
    window, n = 400, 20
    messages = ["".join(rng.choice("abcdefgh ") for _ in range(rng.randint(1, 60))) for _ in range(24)]
    shown = f"`llm.exe chat MODEL {n} --ctx {window}` on a small model with random weights"
    out = llm.run(["chat", model, n, "--ctx", window], stdin="".join(m + "\n" for m in messages).encode()).lines()
    if len(out) != 3 * len(messages):
        raise Fail(f"{shown} with {len(messages)} messages should print 3 lines per message.", f"{3 * len(messages)} lines",
                   f"{len(out)} lines")
    replies = [[int(x) for x in line.split()] for line in out[1::3]]
    asked = [ids(turn_text(m, True)) for m in messages]
    end = ids("<|im_end|>\n")
    small = (window, n, [(len(a), len(r) + len(end)) for a, r in zip(asked, replies)])
    chats = [(WINDOW, longest, [(rng.randint(*message), rng.randint(*reply)) for _ in range(count)])
             for _, count, message, reply, longest in CHATS]
    answers, *big_answers = play(ctx, [small] + chats)
    history = [a + r + end for a, r in zip(asked, replies)]
    first, compared = 0, 0
    for k, ((forget, _), (kept, read, full, _)) in enumerate(zip(answers, follow(small, answers))):
        first += forget
        # the end of the last reply is read together with the new message, and is already part of `kept`
        want = read + (len(end) if kept and read == len(asked[k]) else 0)
        about = f"{shown}, message {k + 1}" + (f", where make_room forgets {forget} turns" if full else "")
        if out[3 * k] != f"prefill {want}":
            raise Fail(f"{about}: `prefill` does not fit the answer of make_room. {kept} tokens of the chat stay, and the "
                       f"message has {len(asked[k])}.", f"prefill {want}", out[3 * k])
        if first == 0 or not replies[k]:
            continue
        text = [t for h in history[first:k] for t in h] + asked[k]
        lines = llm.run(["logits", model, 2], stdin=" ".join(map(str, text + replies[k])).encode()).lines()
        for j, (line, mine) in enumerate(zip(lines[len(text) - 1:], replies[k])):
            best, top, _, second = line.split()
            compared += 1
            if int(best) != mine and float(top) - float(second) > 0.5:
                raise Fail(f"{about}: token {j + 1} of the reply is not the one that your own `logits` gives for the "
                           "text that was kept. On this model, which has one layer, both ways to forget must give the "
                           "same answer. Which rows stay, at which position is each of them now, and which position is "
                           "each key rotated for?", " ".join(map(str, replies[k][:j] + [int(best)])),
                           " ".join(map(str, replies[k][:j + 1])))
    if compared < 100:
        raise RuntimeError(f"only {compared} tokens were compared after the window was full")
    # Then the costs, in two long chats that only make_room plays.
    for (name, *_), chat, answers in zip(CHATS, chats, big_answers):
        rows = list(follow(chat, answers))
        longest = max(m for m, _ in chat[2])
        full = rows[next(k for k, row in enumerate(rows) if row[2]):]  # from the first time that something was forgotten
        ctx.measure(f"most tokens read before an answer ({name})", max(row[1] for row in rows), "tokens", longest,
                    WAIT_LIMIT, think="Which tokens are read again, and could you forget in a way that makes it fewer?")
        ctx.measure(f"fewest tokens of the chat still there ({name})", min(row[0] for row in full), "tokens", None,
                    at_least=KEEP_AT_LEAST, think="What does your rule keep when the turns are ten times longer or shorter?")
        ctx.measure(f"answers from a cache that has seen forgotten text ({name})",
                    100 * sum(not row[3] for row in full) / len(full), "percent of the answers")
