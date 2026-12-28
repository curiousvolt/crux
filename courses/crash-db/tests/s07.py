"""Stage 7: timeout. A member that hears nothing becomes a candidate after 10 to 20 ticks."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import kit  # noqa: E402
from crux_test import Fail  # noqa: E402


def check_requests(p, outs, term, others):
    found = kit.sends(outs, "vote_request")
    targets = sorted(o["to"] for o in found)
    if targets != sorted(others):
        p.bad(f"The election started in term {term}. A vote_request must go to each of the other members, once.",
              f"vote_requests to {sorted(others)}", f"vote_requests to {targets}")
    for o in found:
        b = o["body"]
        want = {"term": term, "candidate": p.nid, "last_index": 0, "last_term": 0}
        for field, value in want.items():
            if b.get(field) != value:
                p.bad(f"A vote_request has a wrong `{field}`. The log is empty, so last_index and last_term are 0.",
                      f"{field} = {value}", f"{field} = {b.get(field)} (message: {kit.fmt_body(b)})")


def one_cluster(ctx, nid, ids, elections):
    p = kit.Probe(ctx, nid, ids)
    others = [i for i in ids if i != nid]
    p.expect_status(role="follower", term=0, leader=None, last_index=0, commit=0, id=nid)
    outs = p.client("r1", "SET", "a", "1")
    r = kit.replies(outs)
    if len(r) != 1 or r[0].get("id") != "r1" or r[0]["ok"] is not False or r[0].get("leader") is not None:
        p.bad("A member that knows no leader must answer a client request with ok false and leader null.",
              '{"type": "reply", "id": "r1", "ok": false, "leader": null}', "; ".join(kit.fmt_out(o) for o in outs) or "no reply")
    seen = []
    for n in range(1, elections + 1):
        used, outs = p.to_candidate(limit=21)
        if used < 10:
            p.bad(f"The member started an election after only {used} ticks. It must wait at least 10 ticks without "
                  "hearing a leader.", "no vote_request before tick 10", f"vote_request after {used} ticks")
        if used > 20:
            p.bad(f"The member started an election only after {used} ticks. The waiting time is a random whole number "
                  "from 10 to 20 ticks, so the election must start by tick 20.", "vote_request by tick 20",
                  f"vote_request at tick {used}")
        seen.append(used)
        if kit.sends(outs) and any(o["type"] == "send" and o["body"].get("kind") != "vote_request" for o in outs):
            p.bad("Only vote_requests are sent when an election starts.")
        check_requests(p, outs, n, others)
        st = p.expect_status(role="candidate", term=n, leader=None)
        outs = p.client(f"q{n}", "GET", "a")
        r = kit.replies(outs)
        if len(r) != 1 or r[0]["ok"] is not False:
            p.bad("A candidate is not the leader, so it must answer a client request with ok false.",
                  "reply with ok false", "; ".join(kit.fmt_out(o) for o in outs) or "no reply")
    return seen


def run(ctx):
    seen = one_cluster(ctx, 1, [1, 2, 3], 12)
    seen += one_cluster(ctx, 4, [1, 2, 3, 4, 5], 8)
    if len(set(seen)) < 2:
        raise Fail(f"The election timeout must be random: a new whole number of ticks from 10 to 20 each time. In "
                   f"{len(seen)} elections it was always {seen[0]} ticks.", "different waiting times", f"{seen[0]} every time")
    if max(seen) - min(seen) < 3:
        raise Fail(f"The election timeout must be spread over 10 to 20 ticks. In {len(seen)} elections the waits were "
                   f"{sorted(seen)}.", "random values between 10 and 20", f"only {min(seen)} to {max(seen)}")
