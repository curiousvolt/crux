"""Stage 8: vote. One vote per term, only to a candidate whose log is at least as up to date; a higher term wins."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import kit  # noqa: E402
from crux_test import Fail  # noqa: E402


def check_reply(p, body, term, granted, what):
    if body.get("term") != term:
        p.bad(f"{what} The vote_reply must carry the member's current term.", f"term = {term}", f"term = {body.get('term')}")
    if body.get("granted") is not granted:
        p.bad(what, f"granted = {granted}", f"granted = {body.get('granted')}")


def exact(ctx):
    p = kit.Probe(ctx, 1, [1, 2, 3])
    body = p.vote_request(2, 1)
    check_reply(p, body, 1, True, "Member 2 asked for a vote in term 1. The node has not voted yet in term 1 and its log "
                                  "is empty, so it must grant.")
    p.expect_status(role="follower", term=1)
    check_reply(p, p.vote_request(3, 1), 1, False, "Member 3 asked for a vote in term 1, but the node already voted for "
                                                  "member 2 in this term. It must refuse.")
    check_reply(p, p.vote_request(2, 1), 1, True, "Member 2 asked again in term 1 (a repeated message). The node voted "
                                                  "for member 2 already, so it must grant again.")
    check_reply(p, p.vote_request(3, 2), 2, True, "Member 3 asked for a vote in term 2, a newer term. The vote of term 1 "
                                                  "does not count there, so it must grant.")
    p.expect_status(role="follower", term=2)
    check_reply(p, p.vote_request(2, 2), 2, False, "Member 2 asked in term 2, but the node voted for member 3 in term 2.")
    check_reply(p, p.vote_request(2, 1), 2, False, "Member 2 asked for a vote in term 1, an old term (the node is in "
                                                  "term 2). It must refuse and answer with its own term, 2.")
    p.expect_status(role="follower", term=2)
    check_reply(p, p.vote_request(3, 2), 2, True, "Member 3 asked again in term 2: the same vote again.")
    # a candidate whose log is longer or newer is fine (this node's log is empty)
    check_reply(p, p.vote_request(2, 5, last_index=7, last_term=4), 5, True, "Member 2 asked in term 5 with a log that "
                "ends at index 7, term 4. The node's log is empty, so the candidate's log is at least as up to date.")
    check_reply(p, p.vote_request(3, 6, last_index=0, last_term=0), 6, True, "Member 3 asked in term 6 with an empty log; "
                "so is the node's.")
    # a message with a higher term makes the node a follower of that term, even with a different kind
    p.expect_status(role="follower", term=6)
    p.msg(2, {"kind": "vote_reply", "term": 9, "granted": False})
    p.expect_status(role="follower", term=9)
    check_reply(p, p.vote_request(3, 9), 9, True, "A vote_reply with term 9 had moved the node to term 9 without a vote "
                                                  "in it. Member 3 now asks in term 9.")
    p.msg(3, {"kind": "vote_reply", "term": 7, "granted": True})  # old: ignored
    p.expect_status(term=9)

    # as a candidate: it voted for itself
    q = kit.Probe(ctx, 2, [1, 2, 3])
    term = q.candidate()
    check_reply(q, q.vote_request(1, term), term, False, f"The node is a candidate in term {term}, so it voted for itself "
                                                         f"in that term. Member 1 asked in the same term: refuse.")
    q.expect_status(role="candidate", term=term)
    body = q.vote_request(3, term + 1)
    check_reply(q, body, term + 1, True, f"A candidate (term {term}) got a vote_request of term {term + 1}. It must "
                                         "become a follower of the new term and grant the vote.")
    q.expect_status(role="follower", term=term + 1)
    # a candidate that sees a vote_reply of a higher term steps down
    r = kit.Probe(ctx, 3, [1, 2, 3])
    term = r.candidate()
    r.msg(1, {"kind": "vote_reply", "term": term + 4, "granted": False})
    r.expect_status(role="follower", term=term + 4)
    # a candidate asked in an old term refuses and stays a candidate
    s = kit.Probe(ctx, 1, [1, 2, 3])
    s.candidate()
    term = s.candidate()  # a second election, so the term is 2
    check_reply(s, s.vote_request(2, term - 1), term, False, "An old vote_request (older term) must be refused with the "
                                                             "node's own term.")
    s.expect_status(role="candidate", term=term)


def random_stream(ctx):
    rng = ctx.rng
    ids = [1, 2, 3, 4, 5]
    p = kit.Probe(ctx, 1, ids)
    m = kit.FollowerModel(1, ids)
    for step in range(160):
        frm = rng.choice([2, 3, 4, 5])
        term = max(1, m.term + rng.choice([-2, -1, 0, 0, 0, 1, 1, 2]))
        if rng.random() < 0.85:
            li, lt = rng.randint(0, 6), rng.randint(0, 4)
            if rng.random() < 0.15 and m.voted is not None:
                frm, term = m.voted, m.term  # a repeat of the vote that was given
            want = m.vote_request({"term": term, "candidate": frm, "last_index": li, "last_term": lt})
            got = p.vote_request(frm, term, li, lt)
            kit.compare_reply(p, got, want, f"Member {frm} asked for a vote in term {term} (step {step + 1}).")
        else:
            granted = rng.random() < 0.5
            m.see_term(term)
            p.msg(frm, {"kind": "vote_reply", "term": term, "granted": granted})
        if step % 7 == 0:
            st = p.status()
            for field, value in (("term", m.term), ("role", "follower")):
                if st[field] != value:
                    p.bad(f"After step {step + 1} the node's status has a wrong `{field}`.", f"{field} = {value}",
                          f"{field} = {st[field]}")


def timer_reset(ctx):
    p = kit.Probe(ctx, 1, [1, 2, 3])
    outs = p.tick(9)  # never enough for an election (see stage 7: the longest silence with a healthy leader)
    if kit.sends(outs, "vote_request"):
        p.bad("The node started an election within 9 ticks of silence. A healthy leader can be silent that long (stage 7).")
    for term in range(1, 8):
        body = p.vote_request(2, term)
        if not body.get("granted"):
            p.bad("A vote that must be granted was refused.", "granted = True", "granted = False")
        outs = p.tick(9)
        if kit.sends(outs, "vote_request"):
            p.bad("The node granted a vote and then started its own election within 9 ticks. Granting a vote starts the "
                  "waiting time again.", "no election in the next 9 ticks", "a vote_request sooner")
    used, _ = p.to_candidate(limit=21)
    p.expect_status(role="candidate", term=8)


def run(ctx):
    exact(ctx)
    random_stream(ctx)
    timer_reset(ctx)
