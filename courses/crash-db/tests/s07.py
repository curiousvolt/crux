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


FAILOVER_MAX = 20  # decision limit: ticks from the last heartbeat to the first election (see the lesson)
HB_EVERY = 3       # the leader's heartbeats in the scenario below are sent every 3 ticks
HB_HELD = {10, 11, 12}  # the 10th, 11th and 12th heartbeats are held back by the network ...
HB_HOLD = 8             # ... by this many ticks, so nothing arrives for a while, and then three arrive together


def heartbeat_scenario(ctx):
    """Decision: the election timeout. A leader sends a heartbeat every 3 ticks for 40 heartbeats. Three of them are
    held back by the network (see HB_HELD). The member must not start an election while heartbeats arrive, and it
    must start one within 20 ticks after the last heartbeat. The floor is the longest silence between two arrivals,
    plus one tick; the test computes it from the arrivals and prints it."""
    p = kit.Probe(ctx, 1, [1, 2, 3])
    beats = []
    for k in range(1, 41):
        late = HB_HOLD if k in HB_HELD else 0
        body = {"kind": "append_request", "term": 1, "leader": 2, "prev_index": 0, "prev_term": 0, "entries": [],
                "commit": 0}
        beats.append((HB_EVERY * k + late, body))
    arrivals = sorted(at for at, _ in beats)
    floor = max(b - a for a, b in zip(arrivals, arrivals[1:])) + 1
    by_tick = {}
    for at, body in beats:
        by_tick.setdefault(at, []).append(body)
    last = arrivals[-1]
    for t in range(1, last + 1):
        for body in by_tick.get(t, []):
            p.msg(2, body)
        if kit.sends(p.tick(), "vote_request"):
            p.bad(f"The member started an election at tick {t}, while the leader's heartbeats were still arriving. "
                  "A member that keeps hearing from a leader must not start an election.",
                  "no vote_request while heartbeats arrive", f"vote_request at tick {t}")
    used = None
    for n in range(1, 41):
        if kit.sends(p.tick(), "vote_request"):
            used = n
            break
    if used is None:
        p.bad("The member did not start an election within 40 ticks after the last heartbeat.",
              f"vote_request by tick {FAILOVER_MAX} after the last heartbeat", "no vote_request")
    kit.report("ticks from the last heartbeat to an election", used, "ticks", FAILOVER_MAX, floor)
    if used > FAILOVER_MAX:
        p.bad(f"The member started an election {used} ticks after the last heartbeat. It must start within "
              f"{FAILOVER_MAX} ticks.", f"at most {FAILOVER_MAX} ticks", f"{used} ticks")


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
        if used > FAILOVER_MAX:
            p.bad(f"The member started an election only after {used} ticks without hearing a leader. The election must "
                  f"start within {FAILOVER_MAX} ticks.", f"vote_request by tick {FAILOVER_MAX}", f"vote_request at tick {used}")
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
    heartbeat_scenario(ctx)
    seen = one_cluster(ctx, 1, [1, 2, 3], 12)
    seen += one_cluster(ctx, 4, [1, 2, 3, 4, 5], 8)
    if len(set(seen)) < 2:
        raise Fail(f"The election timeout must be random: a new whole number of ticks from 10 to 20 each time. In "
                   f"{len(seen)} elections it was always {seen[0]} ticks.", "different waiting times", f"{seen[0]} every time")
    if max(seen) - min(seen) < 3:
        raise Fail(f"The election timeout must be spread over 10 to 20 ticks. In {len(seen)} elections the waits were "
                   f"{sorted(seen)}.", "random values between 10 and 20", f"only {min(seen)} to {max(seen)}")
