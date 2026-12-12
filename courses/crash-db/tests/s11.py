"""Stage 11: commit. Majority and current term; apply in order once; answer after applying; Figure 8."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import kit  # noqa: E402
from kit import ent  # noqa: E402
from crux_test import Fail  # noqa: E402


def expect_replies(p, outs, want, what):
    got = [(r["id"], r["ok"], r.get("value")) for r in kit.replies(outs)]
    if got != want:
        p.bad(what, f"replies {[(i, 'ok', v) for i, _, v in want] if want else 'none'}",
              f"replies {got if got else 'none'}")


def ack(p, term, frm, match):
    return p.msg(frm, {"kind": "append_reply", "term": term, "ok": True, "match": match})


def figure8(ctx):
    p = kit.Probe(ctx, 1, [1, 2, 3, 4, 5])
    e1, e2 = ent(1, "SET", "a", "1", seq=1), ent(2, "SET", "b", "2", seq=2)
    p.expect_append(2, 2, 0, 0, [e1, e2], True)
    term, outs = p.elect([2, 3])
    if term != 3:
        p.bad("The node was in term 2 and must have started an election in term 3.", "term = 3", f"term = {term}")
    ack(p, term, 2, 2)
    ack(p, term, 3, 2)
    st = p.expect_status(role="leader", last_index=2)
    if st["commit"] != 0:
        p.bad("Entry 2 (term 2) is on three of five members (the leader and members 2 and 3), but the leader is in term 3. "
              "An entry of an older term is not committed by counting copies; only an entry of the current term is, "
              "and it takes the earlier ones along. (Otherwise a later leader could still overwrite it: Figure 8 of "
              "the Raft paper.)", "commit = 0", f"commit = {st['commit']}")
    outs = p.client("r1", "SET", "c", "3", client="c1", seq=1)
    expect_replies(p, outs, [], "The new request must not be answered before a majority has it.")
    outs = ack(p, term, 2, 3)
    p.expect_status(commit=0)
    expect_replies(p, outs, [], "Only the leader and member 2 have entry 3 (2 of 5): not committed, no answer yet.")
    outs = ack(p, term, 3, 3)
    p.expect_status(commit=3, last_index=3)
    expect_replies(p, outs, [("r1", True, None)], "Entry 3 (current term) is on three members: it is committed, and "
                   "with it the entries before. The request must be answered now.")


def counting(ctx):
    p = kit.Probe(ctx, 1, [1, 2, 3, 4, 5])
    term, _ = p.elect([2, 3])
    for i in range(3):
        p.client(f"r{i}", "SET", f"k{i}", str(i), client="c1", seq=i + 1)
    p.expect_status(last_index=3, commit=0)
    for _ in range(4):
        outs = ack(p, term, 2, 1)
    p.expect_status(commit=0)
    expect_replies(p, outs, [], "Member 2 said match 1 four times (repeats). That is one member: the leader and member 2 "
                                "are 2 of 5, not a majority.")
    p.msg(4, {"kind": "append_reply", "term": term, "ok": False, "match": 0})
    p.expect_status(commit=0)
    outs = ack(p, term, 3, 3)
    p.expect_status(commit=1)
    expect_replies(p, outs, [("r0", True, None)], "Members 2 and 3 have entry 1, member 3 also has 2 and 3. Entry 1 is on "
                   "three members: committed and answered; entries 2 and 3 are on two members only.")
    outs = ack(p, term, 4, 2)
    p.expect_status(commit=2)
    expect_replies(p, outs, [("r1", True, None)], "Entry 2 is now on the leader and members 3 and 4.")
    outs = ack(p, term, 2, 3)
    p.expect_status(commit=3)
    expect_replies(p, outs, [("r2", True, None)], "Entry 3 is now on the leader and members 3 and 2.")
    outs = ack(p, term, 5, 1)  # late, small: nothing changes
    p.expect_status(commit=3)
    # a stale answer of an old term does not count
    q = kit.Probe(ctx, 1, [1, 2, 3])
    term, _ = q.elect([2])
    q.client("x", "SET", "a", "1")
    q.msg(2, {"kind": "append_reply", "term": term - 1, "ok": True, "match": 1})
    q.expect_status(commit=0)
    outs = ack(q, term, 3, 1)
    q.expect_status(commit=1)
    expect_replies(q, outs, [("x", True, None)], "Entry 1 is on the leader and member 3.")


def machine(ctx):
    p = kit.Probe(ctx, 1, [1, 2, 3])
    term, _ = p.elect([2])
    steps = [("SET", "a", "5", None), ("GET", "a", None, "5"), ("ADD", "a", "3", "8"), ("ADD", "n", "4", "4"),
             ("DEL", "a", None, None), ("GET", "a", None, None), ("ADD", "n", "6", "10"), ("GET", "n", None, "10"),
             ("SET", "n", "7", None), ("ADD", "n", "0", "7"), ("GET", "zz", None, None)]
    for i, (op, key, value, result) in enumerate(steps, 1):
        outs = p.client(f"q{i}", op, key, value, client="c1", seq=i)
        expect_replies(p, outs, [], f"`{op} {key}` must not be answered before it is committed.")
        p.expect_status(last_index=i, commit=i - 1)
        outs = ack(p, term, 2, i)
        expect_replies(p, outs, [(f"q{i}", True, result)],
                       f"After {op} {key} {value or ''} (request {i}) was committed, the answer must be ok with the value "
                       f"{result!r} (SET and DEL give null, GET the value or null, ADD the new number as text).")
        p.expect_status(commit=i)
    # two requests at once are answered in order when both commit
    p.client("m1", "ADD", "t", "2", client="c2", seq=1)
    p.client("m2", "ADD", "t", "3", client="c2", seq=2)
    outs = ack(p, term, 3, 13)
    expect_replies(p, outs, [("m1", True, "2"), ("m2", True, "5")], "Two requests committed together must be applied "
                   "in order and answered in order.")
    # a higher term: a waiting request is answered ok false or not at all, never ok true
    p.client("w1", "SET", "w", "1", client="c3", seq=1)
    outs = p.msg(3, {"kind": "vote_request", "term": term + 5, "candidate": 3, "last_index": 99, "last_term": term + 4})
    for r in kit.replies(outs):
        if r["ok"]:
            p.bad("A leader that stepped down must not answer a waiting request with ok true.")


def follower_commit(ctx):
    p = kit.Probe(ctx, 3, [1, 2, 3])
    a1, b1, c1 = ent(1, "SET", "a", "1", seq=1), ent(1, "SET", "b", "2", seq=2), ent(1, "SET", "c", "3", seq=3)
    p.expect_append(2, 1, 0, 0, [a1, b1, c1], True, commit=0)
    p.expect_status(commit=0, last_index=3)
    p.expect_append(2, 1, 0, 0, [a1, b1], True, commit=2)
    p.expect_status(commit=2)
    p.expect_append(2, 1, 3, 1, [], True, commit=1)
    p.expect_status(commit=2)  # commit never goes back
    p.expect_append(2, 1, 3, 1, [], True, commit=9)
    p.expect_status(commit=3)  # never beyond what it has
    # stale extra entries must not be committed
    q = kit.Probe(ctx, 3, [1, 2, 3])
    q.expect_append(1, 1, 0, 0, [a1, b1, c1], True)
    c2 = ent(2, "SET", "c", "9", seq=4)
    q.expect_append(2, 2, 1, 1, [b1], True, commit=3)
    q.expect_status(commit=2, last_index=3)
    q.expect_append(2, 2, 1, 1, [b1], True, commit=3)
    q.expect_status(commit=2)
    q.expect_append(2, 2, 2, 1, [c2], True, commit=3)
    q.expect_status(commit=3, last_index=3)
    q.log_matches([1, 1, 2])
    r = kit.Probe(ctx, 3, [1, 2, 3])
    r.expect_append(2, 1, 0, 0, [a1, b1], True, commit=0)
    r.expect_append(2, 1, 5, 1, [c1], False, commit=5)
    r.expect_status(commit=0)
    r.expect_append(2, 1, 0, 0, [], True, commit=2)
    r.expect_status(commit=0)  # nothing matched yet: the empty message proves no entries


def sim_run(ctx, ids, label, lossy):
    sim = kit.Sim(ctx, ids)
    for i in ids:
        sim.start(i)
    sim.cfg.update({"loss": 0.1, "dup": 0.1, "dmin": 1, "dmax": 4} if lossy else {"dmin": 1, "dmax": 2})
    sim.per_client = 10
    sim.add_clients(3)
    try:
        for _ in range(60):
            sim.tick(new_ops=False)
        for _ in range(240):
            sim.tick()
        sim.cfg.update({"loss": 0.0, "dup": 0.0, "dmin": 1, "dmax": 2})
        for _ in range(60):
            sim.tick(new_ops=False)
        answered = sum(1 for o in sim.ops if o["resp"] is not None)
        if answered < 8:
            sim.bad(f"{label}: only {answered} requests were answered in 300 ticks.", "most requests answered",
                    f"{answered} answered")
        sim.check_linearizable()
    finally:
        sim.close()


def run(ctx):
    figure8(ctx)
    counting(ctx)
    machine(ctx)
    follower_commit(ctx)
    sim_run(ctx, [1, 2, 3], "3 members", False)
    sim_run(ctx, [1, 2, 3], "3 members, lossy network", True)
    sim_run(ctx, [1, 2, 3, 4, 5], "5 members, lossy network", True)
