"""Stage 9: leader. Votes from a majority make a leader; heartbeats; following a leader; one leader per term."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import kit  # noqa: E402
from crux_test import Fail  # noqa: E402


HB_SILENCE = 12  # decision: a follower that hears nothing for this many ticks starts an election
HB_LIMIT_FACTOR = 2  # decision: heartbeats sent may be at most this many times the floor
HB_TICKS = 100
HB_DELAY = 4  # the network delays every other message by this many ticks (0 for the others)


def heartbeats(p, term, outs, others, ticks, ids_with_gap=3, prev=0, prev_term=0):
    """Tick `ticks` times. Each append_request must be a valid heartbeat (its period is the learner's choice,
    see decision_heartbeats)."""
    last = {o: 0 for o in others}
    for o in others:
        kit.head_check(p, outs, o, term, p.nid, prev, prev_term, [], commit=0, what="first append_request after the election")
    for t in range(1, ticks + 1):
        outs = p.tick()
        for o in others:
            found = kit.sends(outs, "append_request", o)
            if found:
                last[o] = t
                kit.head_check(p, outs, o, term, p.nid, prev, prev_term, [], what="heartbeat")


def decision_heartbeats(ctx):
    """Decision: how often the leader sends heartbeats. The leader (member 1) is idle for 100 ticks. Each message
    arrives after a delay of 0 or 4 ticks, alternately. A follower must never hear nothing for 12 ticks, counting
    from the election and to the end of the run. Two counted limits per follower: the silence (in ticks) must stay
    below 12, and the messages sent in the 100 ticks must be at most twice the floor, which the learner computes
    from the longest period the silence rule allows."""
    p = kit.Probe(ctx, 1, [1, 2, 3])
    term, outs = p.elect([2])
    arrivals = {2: [0], 3: [0]}
    sent = {2: 0, 3: 0}
    seen = {2: 0, 3: 0}
    for t in range(1, HB_TICKS + 1):
        outs = p.tick()
        for f in (2, 3):
            for _ in kit.sends(outs, "append_request", f):
                delay = 0 if seen[f] % 2 == 0 else HB_DELAY
                arrivals[f].append(t + delay)
                seen[f] += 1
                sent[f] += 1
    worst = 0
    for f in (2, 3):
        a = sorted(arrivals[f])
        gaps = [y - x for x, y in zip(a, a[1:])] + [HB_TICKS - a[-1]]
        worst = max(worst, max(gaps))
    longest_period = HB_SILENCE - 1 - HB_DELAY
    floor = HB_TICKS // longest_period
    most = max(sent.values())
    kit.report("heartbeats sent to one follower in 100 ticks", most, "messages", HB_LIMIT_FACTOR * floor, floor)
    if worst >= HB_SILENCE:
        p.bad(f"A follower heard nothing for {worst} ticks. A follower starts an election after {HB_SILENCE} ticks "
              "without hearing from its leader, so the leader must send more often.",
              f"a silence below {HB_SILENCE} ticks", f"{worst} ticks")
    if most > HB_LIMIT_FACTOR * floor:
        p.bad(f"The leader sent {most} messages to one follower in 100 ticks. The limit is {HB_LIMIT_FACTOR * floor}, "
              f"twice the floor. A heartbeat every few ticks is more than the silence rule needs.",
              f"at most {HB_LIMIT_FACTOR * floor} messages", f"{most} messages")


def directed(ctx):
    # 3 members: one vote besides its own is enough, and no vote is not
    p = kit.Probe(ctx, 1, [1, 2, 3])
    term = p.candidate()
    p.tick(25)
    p.expect_status(role="candidate")  # still alone: the vote of itself is not a majority (and it started again)
    term = p.status()["term"]
    p.msg(2, {"kind": "vote_reply", "term": term, "granted": False})
    p.expect_status(role="candidate")
    outs = p.msg(3, {"kind": "vote_reply", "term": term, "granted": True})
    p.expect_status(role="leader", term=term)
    heartbeats(p, term, outs, [2, 3], 30)
    # a leader answers clients with ok false? no: it is the leader. A new term of a rival makes it step down
    outs = p.msg(3, {"kind": "vote_request", "term": term + 1, "candidate": 3, "last_index": 0, "last_term": 0})
    p.expect_status(role="follower", term=term + 1)
    # five members: a majority is 3 counting itself; each voter counts once; only the current term
    q = kit.Probe(ctx, 1, [1, 2, 3, 4, 5])
    term = q.candidate()
    for _ in range(3):
        q.msg(2, {"kind": "vote_reply", "term": term, "granted": True})
    q.expect_status(role="candidate")
    q.msg(3, {"kind": "vote_reply", "term": term, "granted": False})
    q.msg(4, {"kind": "vote_reply", "term": term - 1, "granted": True})  # an old term
    q.msg(5, {"kind": "vote_reply", "term": 0, "granted": True})
    q.expect_status(role="candidate")
    outs = q.msg(3, {"kind": "vote_reply", "term": term, "granted": True})
    q.expect_status(role="leader", term=term)
    heartbeats(q, term, outs, [2, 3, 4, 5], 12)
    # votes of an earlier election do not count in a later one
    r = kit.Probe(ctx, 1, [1, 2, 3, 4, 5])
    t1 = r.candidate()
    r.msg(2, {"kind": "vote_reply", "term": t1, "granted": True})
    t2 = r.candidate()
    if t2 != t1 + 1:
        r.bad("A second election must use the next term.", f"term = {t1 + 1}", f"term = {t2}")
    r.msg(3, {"kind": "vote_reply", "term": t2, "granted": True})
    r.msg(4, {"kind": "vote_reply", "term": t1, "granted": True})
    r.expect_status(role="candidate", term=t2)

    # following a leader
    f = kit.Probe(ctx, 3, [1, 2, 3])
    body = f.append(2, 4, 0, 0, [])
    if body != {"kind": "append_reply", "term": 4, "ok": True, "match": 0} and (body.get("ok"), body.get("match"), body.get("term")) != (True, 0, 4):
        f.bad("A heartbeat of a new leader (term 4) must be answered ok true, match 0, term 4.", "ok true, match 0, term 4",
              kit.fmt_body(body))
    f.expect_status(role="follower", term=4, leader=2)
    outs = f.client("r9", "SET", "a", "1")
    rep = kit.replies(outs)
    if len(rep) != 1 or rep[0]["ok"] is not False or rep[0].get("leader") != 2:
        f.bad("A follower that knows the leader must answer a client request with ok false and that leader's number.",
              '{"type": "reply", "id": "r9", "ok": false, "leader": 2}', "; ".join(kit.fmt_out(o) for o in outs) or "no reply")
    body = f.append(1, 3, 0, 0, [])  # an old term
    if body.get("ok") is not False or body.get("term") != 4 or body.get("match") != 0:
        f.bad("An append_request of an old term (3, the member is in term 4) must be answered ok false with the member's "
              "own term.", "ok false, term 4, match 0", kit.fmt_body(body))
    f.expect_status(role="follower", term=4, leader=2)
    # heartbeats keep it a follower; without them it starts an election
    for _ in range(20):
        if kit.sends(f.tick(5), "vote_request"):
            f.bad("The member started an election although heartbeats kept arriving every 5 ticks. A valid "
                  "append_request starts the waiting time again.")
        f.append(2, 4, 0, 0, [])
    used, outs = f.to_candidate()
    if used < 10:
        f.bad("Election after fewer than 10 ticks since the last heartbeat.")
    f.expect_status(role="candidate", term=5)
    # a candidate that gets an append_request of its own term follows that leader
    body = f.append(1, 5, 0, 0, [])
    if not body.get("ok"):
        f.bad("A candidate must accept an append_request of its own term.", "ok = True", "ok = False")
    f.expect_status(role="follower", term=5, leader=1)
    # a leader that gets an append_request of a higher term follows it
    g = kit.Probe(ctx, 1, [1, 2, 3])
    term, _ = g.elect([2])
    body = g.append(3, term + 2, 0, 0, [])
    if not body.get("ok"):
        g.bad("A leader got an append_request of a higher term; it must follow that leader and answer ok true.",
              "ok = True", "ok = False")
    g.expect_status(role="follower", term=term + 2, leader=3)


def sim_run(ctx, ids, label, kills, lossy):
    sim = kit.Sim(ctx, ids)
    for i in ids:
        sim.start(i)
    sim.cfg.update({"loss": 0.15, "dup": 0.1, "dmin": 1, "dmax": 5} if lossy else {"dmin": 1, "dmax": 2})
    try:
        for _ in range(160 if not lossy else 300):
            sim.tick(new_ops=False)
        if not lossy:
            leader = sim.leader_now()
            if leader is None:
                sim.bad(f"{label}: after 160 ticks with no trouble there is still no leader.")
            term = sim.status[leader]["term"]
            for i in ids:
                st = sim.status[i]
                if i != leader and (st["role"] != "follower" or st["term"] != term or st["leader"] != leader):
                    sim.bad(f"{label}: member {leader} is leader of term {term}, but member {i} reports {kit.fmt_out(st)}.",
                            f"follower of {leader} in term {term}", kit.fmt_out(st))
            for count, victim in enumerate(kills):
                dead = leader if victim == "leader" else sim.rng.choice([i for i in sim.up() if i != leader])
                sim.stop(dead)
                if victim == "leader":
                    old_term = term
                    for _ in range(120):
                        sim.tick(new_ops=False)
                        nl = sim.leader_now()
                        if nl is not None and nl != dead and sim.status[nl]["term"] > old_term:
                            break
                    else:
                        sim.bad(f"{label}: the leader (member {dead}) disappeared; the others elected no new leader "
                                "within 120 ticks.")
                    leader, term = nl, sim.status[nl]["term"]
            if len(sim.up()) < len(ids) // 2 + 1:
                for _ in range(120):
                    sim.tick(new_ops=False)
                    for i in sim.up():
                        st = sim.status[i]
                        if st["role"] == "leader" and st["term"] > term:
                            sim.bad(f"{label}: member {i} became leader of term {st['term']} with only "
                                    f"{len(sim.up())} of {len(ids)} members alive. A leader needs votes from a majority.")
    finally:
        sim.close()


def run(ctx):
    decision_heartbeats(ctx)
    directed(ctx)
    sim_run(ctx, [1, 2, 3], "3 members", ["leader"], False)
    sim_run(ctx, [1, 2, 3, 4, 5], "5 members", ["leader", "other", "other"], False)
    sim_run(ctx, [1, 2, 3], "3 members, lossy network", [], True)
    sim_run(ctx, [1, 2, 3, 4, 5], "5 members, lossy network", [], True)
