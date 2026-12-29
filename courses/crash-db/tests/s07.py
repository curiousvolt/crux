"""Stage 7: timeout. A member that hears nothing for its waiting time starts an election.

The decision is the waiting time. Two costs pull against each other: how long the cluster has no leader after a real
failure, and how long a silence of a healthy leader the member survives. The test reads the waiting times the program
really uses, then plays failures with them on the network of the lesson."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import kit  # noqa: E402

BEAT = 3                # the leader in this stage sends a heartbeat every 3 ticks
SILENCE = 2 * BEAT + kit.DELAY[1] - kit.DELAY[0]  # one heartbeat lost, the next one slow: 9 ticks with no news
SAFE_WAIT = SILENCE + 1
FAILOVER_LIMIT = 30     # decision: ticks without a leader after a failure, on average (see the lesson)
FAILOVER_FLOOR = SAFE_WAIT + 2 * kit.DELAY[0]  # the shortest safe wait, then a request and an answer, both fast
FAILURES = 2000
EPISODES, ROUNDS = 60, 5
NO_LEADER = 1000        # stop looking for a leader after this many ticks


def heartbeat(term, leader):
    return {"kind": "append_request", "term": term, "leader": leader, "prev_index": 0, "prev_term": 0, "entries": [],
            "commit": 0}


def check_requests(p, outs, term, others):
    for other in others:
        found = kit.sends(outs, "vote_request", other)
        if len(found) != 1:
            p.bad(f"When an election starts, one vote_request must go to each other member. Member {other} got {len(found)}.",
                  f"one vote_request to each of {others}", "; ".join(kit.fmt_out(o) for o in outs) or "no output")
        b = found[0]["body"]
        want = {"term": term, "candidate": p.nid, "last_index": 0, "last_term": 0}
        for field, value in want.items():
            if b.get(field) != value:
                p.bad(f"A vote_request has a wrong `{field}`. The log is empty, so last_index and last_term are 0.",
                      f"{field} = {value}", f"{field} = {b.get(field)} (message: {kit.fmt_body(b)})")


def one_member(ctx, nid, ids, elections):
    """The rules that do not depend on the waiting time."""
    p = kit.Probe(ctx, nid, ids)
    others = [i for i in ids if i != nid]
    p.expect_status(role="follower", term=0, leader=None, last_index=0, commit=0, id=nid)
    outs = p.client("r1", "SET", "a", "1")
    r = kit.replies(outs)
    if len(r) != 1 or r[0].get("id") != "r1" or r[0]["ok"] is not False or r[0].get("leader") is not None:
        p.bad("A member that knows no leader must answer a client request with ok false and leader null.",
              '{"type": "reply", "id": "r1", "ok": false, "leader": null}', "; ".join(kit.fmt_out(o) for o in outs) or "no reply")
    for n in range(1, elections + 1):
        _, outs = p.to_candidate()
        if any(o["type"] == "send" and o["body"].get("kind") != "vote_request" for o in outs):
            p.bad("Only vote_requests are sent when an election starts.")
        check_requests(p, outs, n, others)
        p.expect_status(role="candidate", term=n, leader=None)
        outs = p.client(f"q{n}", "GET", "a")
        r = kit.replies(outs)
        if len(r) != 1 or r[0]["ok"] is not False:
            p.bad("A candidate is not the leader, so it must answer a client request with ok false.",
                  "reply with ok false", "; ".join(kit.fmt_out(o) for o in outs) or "no reply")
    # a heartbeat of a newer term ends the candidacy
    p.msg(others[0], heartbeat(elections + 1, others[0]))
    p.expect_status(role="follower", term=elections + 1)


def waits(ctx, nid, ids):
    """The waiting times this member uses: for each of EPISODES heartbeats, the ticks to the first election and
    between the next ones. The program's `random` module is seeded, so a run can be repeated."""
    env = kit.fault_env(ctx.tmp / f"waits-{nid}.log", seed=ctx.rng.randrange(1, 1 << 30))
    p = kit.Probe(ctx, nid, ids, env=env)
    leader = next(i for i in ids if i != nid)
    found, term = [], 0
    for _ in range(EPISODES):
        term += ROUNDS + 1
        p.msg(leader, heartbeat(term, leader))
        found.append([p.to_candidate()[0] for _ in range(ROUNDS)])
    return found


def failover(rng, ids, waits_of):
    """Ticks from the last heartbeat until one of the members `ids` has a majority. The members, the votes and the
    messages follow the rules of stages 8 and 9; the waiting times are the learner's."""
    size = len(waits_of)
    plan = {i: iter(rng.choice(waits_of[i])) for i in ids}
    last = {}

    def wait(i):
        last[i] = next(plan[i], None) or rng.choice(waits_of[i])[-1]
        return last[i]

    term, voted, votes = dict.fromkeys(ids, 0), dict.fromkeys(ids), {i: set() for i in ids}
    stands = {i: rng.randint(0, BEAT) + wait(i) for i in ids}  # the last heartbeat did not reach all at once
    net = []
    for now in range(1, NO_LEADER):
        for _, kind, frm, to, t, yes in sorted(m for m in net if m[0] == now):
            if t > term[to]:
                term[to], voted[to], votes[to] = t, None, set()
            if kind == "ask":
                grant = t == term[to] and voted[to] is None
                if grant:
                    voted[to], stands[to] = frm, now + wait(to)
                net.append((now + rng.randint(*kit.DELAY), "vote", to, frm, term[to], grant))
            elif yes and t == term[to] and votes[to]:
                votes[to].add(frm)
                if len(votes[to]) > size // 2:
                    return now
        net = [m for m in net if m[0] > now]
        for i in ids:
            if stands[i] <= now:
                term[i] += 1
                voted[i], votes[i], stands[i] = i, {i}, now + wait(i)
                net += [(now + rng.randint(*kit.DELAY), "ask", i, o, term[i], None) for o in ids if o != i]
    return NO_LEADER


def waiting_time(ctx, rule=""):
    ids = [1, 2, 3]
    # a healthy leader that is silent for 9 ticks, again and again: never a reason for an election
    p = kit.Probe(ctx, 1, ids, env=kit.fault_env(ctx.tmp / "silence.log", seed=ctx.rng.randrange(1, 1 << 30)))
    for n in range(200):
        p.msg(2, heartbeat(1, 2))
        if kit.sends(p.tick(SILENCE), "vote_request"):
            p.bad(rule + f"The leader is healthy and sends a heartbeat every {BEAT} ticks. One was lost and the next was slow, so "
                  f"the member heard nothing for {SILENCE} ticks, and it started an election. This was silence number "
                  f"{n + 1} of 200. Work out the longest silence again, from the lesson's network.",
                  f"no election during {SILENCE} silent ticks", "a vote_request")
    waits_of = {i: waits(ctx, i, ids) for i in ids}
    times = [failover(ctx.rng, [i for i in ids if i != 1 + n % 3], waits_of) for n in range(FAILURES)]
    ctx.measure("time without a leader, average of 2,000 failures", sum(times) / len(times), "ticks", FAILOVER_FLOOR,
                FAILOVER_LIMIT, think="Two members that stand at nearly the same time split the votes and must both wait "
                                      "again. How often does that happen with your waiting times?")
    shortest = min(first for i in ids for first, *_ in waits_of[i])
    ctx.measure("longest silence your members survive", shortest - 1, "ticks", at_least=SILENCE)


def run(ctx):
    one_member(ctx, 1, [1, 2, 3], 6)
    one_member(ctx, 4, [1, 2, 3, 4, 5], 6)
    waiting_time(ctx)
