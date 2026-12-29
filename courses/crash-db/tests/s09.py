"""Stage 9: leader. Votes from a majority make a leader; heartbeats; following a leader; one leader per term."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import kit  # noqa: E402
import s07  # noqa: E402
from crux_test import Fail  # noqa: E402

IDLE_TICKS = 5000    # how long the healthy, idle cluster runs
MESSAGE_LIMIT = 60   # decision: heartbeats to one follower in 100 ticks (see the lesson)
ELECTION_LIMIT = 5   # decision: elections nobody needed, in the whole run
# The cluster must have a new leader within 30 ticks of a failure (stage 7), so no follower can be left without news
# for more than 30 ticks: that is at least 100/30 messages in 100 ticks.
MESSAGE_FLOOR = round(100 / 30, 1)


def heartbeats(p, term, outs, others, ticks, prev=0, prev_term=0):
    """Tick `ticks` times. Each append_request must be a valid heartbeat; how often it comes is the learner's choice
    (see idle_cluster), but one must come within 30 ticks."""
    for o in others:
        kit.head_check(p, outs, o, term, p.nid, prev, prev_term, [], commit=0, what="first append_request after the election")
    seen = set()
    for _ in range(ticks):
        outs = p.tick()
        for o in others:
            if kit.sends(outs, "append_request", o):
                seen.add(o)
                kit.head_check(p, outs, o, term, p.nid, prev, prev_term, [], what="heartbeat")
    if seen != set(others):
        p.bad(f"The leader sent no heartbeat to member {min(set(others) - seen)} in {ticks} ticks.",
              "an append_request to every other member", "nothing")


def idle_cluster(ctx):
    """Decision: how often the leader sends, together with the waiting time of stage 7. Three real members run on the
    lesson's network (1 to 4 ticks, one message in ten lost) and nobody fails. Two costs: the messages the leader
    sends, and the elections that happen although the leader is healthy. The third cost, the time without a leader
    after a real failure, is measured again as in stage 7, because a longer wait pays for fewer messages there."""
    rng, ids = ctx.rng, [1, 2, 3]
    trace = kit.Trace()
    nodes = {i: kit.Node(ctx, i, ids, ctx.tmp / f"idle{i}", trace,
                         env=kit.fault_env(ctx.tmp / f"idle{i}.log", seed=rng.randrange(1, 1 << 30))) for i in ids}
    net, sent, terms, start, now, serial = [], 0, set(), None, 0, 0

    def take(i, outs):
        nonlocal sent, serial
        for o in kit.sends(outs):
            body = o["body"]
            if body.get("kind") == "append_request" and start is not None:
                sent += 1
            if body.get("kind") == "vote_request":
                terms.add(body.get("term"))
            if start is None or rng.random() >= kit.LOSS:  # the first election runs on a calm network
                serial += 1
                net.append((now + rng.randint(*kit.DELAY), serial, i, o["to"], body))

    while start is None or now < start + IDLE_TICKS:
        now += 1
        due = sorted((m for m in net if m[0] <= now), key=lambda m: m[1])
        net[:] = [m for m in net if m[0] > now]
        for _, _, frm, to, body in due:
            take(to, nodes[to].feed({"type": "message", "from": frm, "body": body}))
        for i in ids:
            take(i, nodes[i].feed({"type": "tick"}))
        if start is None:
            if [nodes[i].status()["role"] for i in ids].count("leader") == 1:
                start = now
                terms.clear()
            elif now > 20 * kit.MAX_WAIT:
                raise Fail(trace.note(f"Three members ran for {now} ticks on a calm network and none became leader."),
                           "one leader", "no leader")
    ctx.measure("heartbeats to one follower in 100 ticks", sent / (IDLE_TICKS / 100) / 2, "messages", MESSAGE_FLOOR,
                MESSAGE_LIMIT, think="Which of these messages would a follower have missed?")
    ctx.measure(f"needless elections in {IDLE_TICKS:,} ticks", len(terms), "elections", limit=ELECTION_LIMIT,
                think="Nobody failed in this run. How many heartbeats in a row can the network lose before a follower "
                      "gives up, and which two numbers of yours decide that?")


def directed(ctx):
    # 3 members: one vote besides its own is enough, and no vote is not
    p = kit.Probe(ctx, 1, [1, 2, 3])
    term = p.candidate()
    p.tick(kit.MAX_WAIT)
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
    heartbeats(q, term, outs, [2, 3, 4, 5], 30)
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
    f.to_candidate()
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
    directed(ctx)
    sim_run(ctx, [1, 2, 3], "3 members", ["leader"], False)
    sim_run(ctx, [1, 2, 3, 4, 5], "5 members", ["leader", "other", "other"], False)
    sim_run(ctx, [1, 2, 3], "3 members, lossy network", [], True)
    sim_run(ctx, [1, 2, 3, 4, 5], "5 members, lossy network", [], True)
    idle_cluster(ctx)
    s07.waiting_time(ctx, "As in stage 7, a member must stay quiet for this long, however often your own leader sends. ")
