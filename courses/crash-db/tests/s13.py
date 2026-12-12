"""Stage 13: once. A repeated request takes effect once and gets the first answer again."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import kit  # noqa: E402
from kit import ent  # noqa: E402
from crux_test import Fail  # noqa: E402


def ack_all(p, term, member=2):
    st = p.status()
    return p.msg(member, {"kind": "append_reply", "term": term, "ok": True, "match": st["last_index"]})


def answers(outs):
    return [(r["id"], r.get("value")) for r in kit.replies(outs) if r["ok"]]


def settle(p, term, outs, ids, what, member=2):
    """Collect the replies for ids, acknowledging what the leader has when nothing came by itself."""
    got = answers(outs)
    if not any(i in ids for i, _ in got):
        got += answers(ack_all(p, term, member))
    for i, v in got:
        if i not in ids:
            p.bad(f"{what} An answer arrived for request id {i!r}, which is not one of {ids}.")
    return got


def need(p, got, ids, value, what, all_ids=False):
    bad = [(i, v) for i, v in got if v != value]
    if bad or not got or (all_ids and sorted(i for i, _ in got) != sorted(ids)):
        p.bad(what, f"answers ok with value {value!r} for {'every id in ' if all_ids else 'at least one of '}{ids}",
              f"answers {got}" if got else "no answer")


def leader_directed(ctx):
    p = kit.Probe(ctx, 1, [1, 2, 3])
    term, _ = p.elect([2])
    outs = p.client("a1", "ADD", "x", "5", client="c1", seq=1)
    got = settle(p, term, outs, ["a1"], "ADD x 5.")
    need(p, got, ["a1"], "5", "First try of `ADD x 5` (client c1, seq 1).")
    outs = p.client("a2", "ADD", "x", "5", client="c1", seq=1)
    got = settle(p, term, outs, ["a2"], "Repeat of ADD x 5.")
    need(p, got, ["a2"], "5", "The same request (client c1, seq 1) was sent again, after it was answered. It must get the "
         "first answer again, `5`, and must not add 5 once more.")
    outs = p.client("g1", "GET", "x", None, client="c1", seq=2)
    got = settle(p, term, outs, ["g1"], "GET.")
    need(p, got, ["g1"], "5", "After `ADD x 5` and one repeat of it, `GET x` must give 5. The repeat took effect again.")
    # a repeat while the first try is still waiting for the majority
    p.client("b1", "ADD", "x", "1", client="c1", seq=3)
    outs = p.client("b2", "ADD", "x", "1", client="c1", seq=3)
    got = settle(p, term, outs, ["b1", "b2"], "ADD x 1 twice before any acknowledgement.")
    need(p, got, ["b1", "b2"], "6", "`ADD x 1` (c1, seq 3) was sent twice while waiting. The answer must be 6 and the "
         "request must take effect once.")
    if "b2" not in [i for i, _ in got]:
        p.bad("The repeat (id b2) was never answered.", "an answer for b2", f"answers {got}")
    outs = p.client("g2", "GET", "x", None, client="c1", seq=4)
    need(p, settle(p, term, outs, ["g2"], "GET."), ["g2"], "6", "`GET x` after ADD x 1 (sent twice) must give 6.")
    # clients are independent
    outs = p.client("d1", "ADD", "x", "10", client="c2", seq=1)
    need(p, settle(p, term, outs, ["d1"], "ADD."), ["d1"], "16", "Another client (c2) with seq 1 is a different request: "
         "`ADD x 10` gives 16.")
    # the first answer again, even if the data changed
    outs = p.client("e1", "GET", "x", None, client="c1", seq=5)
    need(p, settle(p, term, outs, ["e1"], "GET."), ["e1"], "16", "GET x.")
    outs = p.client("e2", "SET", "x", "1", client="c2", seq=2)
    settle(p, term, outs, ["e2"], "SET.")
    outs = p.client("e3", "GET", "x", None, client="c1", seq=5)
    need(p, settle(p, term, outs, ["e3"], "GET repeat."), ["e3"], "16", "The `GET x` (c1, seq 5) answered 16 earlier. Client "
         "c1 sends it again; it must get the first answer, 16, even though x is 1 now.")
    outs = p.client("e4", "ADD", "x", "1", client="c2", seq=3)
    need(p, settle(p, term, outs, ["e4"], "ADD."), ["e4"], "2", "ADD x 1 after SET x 1.")


def restart_directed(ctx):
    import s12
    c = s12.Cut(ctx, 1, [1, 2, 3], "once-restart")
    p = c.p
    term, _ = p.elect([2])
    outs = p.client("a1", "ADD", "x", "5", client="c1", seq=1)
    need(p, settle(p, term, outs, ["a1"], "ADD."), ["a1"], "5", "ADD x 5.")
    outs = p.client("a2", "SET", "x", "1", client="c2", seq=1)
    settle(p, term, outs, ["a2"], "SET.")
    p = c.cut()
    term, _ = p.elect([2])
    ack_all(p, term)
    outs = p.client("a3", "ADD", "x", "5", client="c1", seq=1)
    got = settle(p, term, outs, ["a3"], "Repeat after restart.")
    need(p, got, ["a3"], "5", "Request (c1, seq 1) `ADD x 5` was answered with 5 before the node was stopped and restarted. "
         "Sent again, it must get 5 again and not add again.")
    outs = p.client("a4", "GET", "x", None, client="c1", seq=2)
    need(p, settle(p, term, outs, ["a4"], "GET."), ["a4"], "1", "x was set to 1 by another client after the ADD; `GET x` "
         "must give 1 (the repeated ADD must not have run again).")


def takeover_directed(ctx):
    # an entry that the new leader knows only from the old leader, committed or not
    for known_commit in (1, 0):
        p = kit.Probe(ctx, 2, [1, 2, 3])
        first = ent(1, "ADD", "x", "5", client="c1", seq=1)
        p.expect_append(1, 1, 0, 0, [first], True, commit=known_commit)
        term, _ = p.elect([3])
        ack_all(p, term, 3)
        outs = p.client("t1", "ADD", "x", "5", client="c1", seq=1)
        got = settle(p, term, outs, ["t1"], "Repeat at the new leader.", member=3)
        need(p, got, ["t1"], "5", "The old leader answered (c1, seq 1) `ADD x 5` with 5; its answer was lost and the client "
             "asks the new leader (which has the entry in its log, committed there: " + str(bool(known_commit)) + "). It "
             "must answer 5 and must not add again.")
        outs = p.client("t2", "GET", "x", None, client="c1", seq=2)
        need(p, settle(p, term, outs, ["t2"], "GET.", member=3), ["t2"], "5", "After the takeover `GET x` must give 5.")
    # a repeat sent to a member that is not the leader gets ok false and a leader hint
    q = kit.Probe(ctx, 3, [1, 2, 3])
    q.append(1, 2, 0, 0, [])
    outs = q.client("n1", "ADD", "x", "5", client="c1", seq=1)
    r = kit.replies(outs)
    if len(r) != 1 or r[0]["ok"] is not False or r[0].get("leader") != 1:
        q.bad("A follower must send a repeated request away too: ok false and the leader's number.",
              "ok false, leader 1", "; ".join(kit.fmt_out(o) for o in outs) or "no reply")


def run(ctx):
    leader_directed(ctx)
    takeover_directed(ctx)
    restart_directed(ctx)
    kit.chaos_run(ctx, [1, 2, 3], "3 members", 220, loss=0.1, dup=0.1, dmax=4, kill_rate=0.02, clients=3, per_client=8)
    kit.chaos_run(ctx, [1, 2, 3, 4, 5], "5 members", 160, loss=0.1, dup=0.1, dmax=4, kill_rate=0.02, clients=3,
                  per_client=8)
