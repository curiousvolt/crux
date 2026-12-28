"""Stage 10: replicate. Followers accept entries only when prev matches; the leader sends its log and steps back."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import kit  # noqa: E402
from kit import ent  # noqa: E402
from crux_test import Fail  # noqa: E402


def follower_directed(ctx):
    p = kit.Probe(ctx, 1, [1, 2, 3])
    e1, e2, e3 = ent(1, "SET", "a", "1", seq=1), ent(1, "SET", "b", "2", seq=2), ent(2, "SET", "c", "3", seq=3)
    p.expect_append(2, 2, 0, 0, [e1, e2, e3], True, why="The node's log is empty and prev_index is 0, so it must accept.")
    p.log_matches([1, 1, 2])
    p.expect_append(2, 2, 0, 0, [e1], True, why="A late message with only the first entry. The entries match what the "
                    "node has, so it is ok (match 1), and nothing may be removed.")
    p.log_matches([1, 1, 2])
    p.expect_append(2, 2, 0, 0, [e1, e2, e3], True, why="The same message again (a repeat) is fine.")
    p.expect_append(2, 2, 1, 1, [e2], True, why="Entry 2 again, prev 1@1 matches.")
    p.log_matches([1, 1, 2])
    p.expect_append(2, 2, 5, 2, [ent(2)], False, why="prev_index 5 is beyond the node's 3 entries, so it must refuse.")
    p.expect_append(2, 2, 3, 3, [ent(3)], False, why="The entry at index 3 has term 2, not 3: refuse.")
    p.expect_append(2, 2, 2, 2, [], False, why="The entry at index 2 has term 1, not 2: refuse.")
    p.log_matches([1, 1, 2])
    e4 = ent(2, "ADD", "n", "4", seq=4)
    p.expect_append(2, 2, 3, 2, [e4], True, why="A new entry after the end.")
    p.log_matches([1, 1, 2, 2])
    # a new leader (term 3) whose log differs from index 2 on
    e2x = ent(3, "SET", "b", "9", seq=5)
    p.expect_append(3, 3, 1, 1, [e2x], True, why="Entry 2 of the new leader has term 3, but the node has term 1 there: "
                    "a conflict. The node must replace its entries from index 2 on.")
    p.log_matches([1, 3])
    p.expect_append(3, 3, 0, 0, [e1], True, why="An old, short message of the same leader.")
    p.log_matches([1, 3])
    p.expect_append(3, 3, 1, 1, [e2x], True)
    p.log_matches([1, 3])
    body = p.append(2, 2, 0, 0, [e1])
    if body.get("ok") is not False or body.get("term") != 3:
        p.bad("An append_request of the old term 2 (the node is in term 3) must be refused with the node's term.",
              "ok false, term 3", kit.fmt_body(body))
    p.log_matches([1, 3])
    e3x = ent(3, "SET", "c", "7", seq=6)
    p.expect_append(3, 3, 0, 0, [e1, e2x, e3x], True, why="Two entries match, the third is new.")
    p.log_matches([1, 3, 3])
    e1y = ent(4, "SET", "z", "1", seq=7)
    p.expect_append(2, 4, 0, 0, [e1y], True, why="The new leader's first entry (term 4) conflicts with the node's first "
                    "entry (term 1): everything is replaced.")
    p.log_matches([4])
    # entries after the leader's last one stay until a conflict arrives
    p.expect_append(2, 4, 0, 0, [e1y, ent(4, seq=8), ent(4, seq=9)], True)
    p.expect_append(2, 4, 0, 0, [e1y], True, why="A shorter message that matches must not shorten the log.")
    p.log_matches([4, 4, 4])
    # a member that is a candidate or leader follows a leader of a higher term too
    p.status()


def vote_log(ctx):
    p = kit.Probe(ctx, 1, [1, 2, 3])
    p.expect_append(2, 2, 0, 0, [ent(1, seq=1), ent(1, seq=2), ent(2, seq=3)], True)
    cases = [(5, 1, False, "a longer log, but its last entry has an older term (1 < 2): the node's log is more up to date"),
             (100, 1, False, "a much longer log whose last entry is older"),
             (3, 1, False, "same length, older last term"),
             (2, 2, False, "same last term but shorter"),
             (3, 2, True, "same last term and same length"),
             (4, 2, True, "same last term and longer"),
             (1, 3, True, "a shorter log whose last entry has a newer term"),
             (0, 0, False, "an empty log"),
             (3, 3, True, "newer last term")]
    term = 2
    for li, lt, granted, why in cases:
        term += 1
        body = p.vote_request(2, term, li, lt)
        if body.get("granted") is not granted:
            p.bad(f"Member 2 asked for a vote in term {term}; its log ends at index {li}, term {lt}. The node's log ends "
                  f"at index 3, term 2. The candidate has {why}. A vote is granted only if the candidate's last term is "
                  "higher, or equal with at least as many entries.", f"granted = {granted}", f"granted = {body.get('granted')}")


def check_slice(p, outs, to, term, prev, prev_term, remaining, what):
    found = kit.sends(outs, "append_request", to)
    if len(found) != 1:
        p.bad(f"I expected exactly one append_request to member {to} ({what}).", f"one append_request to {to}",
              "; ".join(kit.fmt_out(o) for o in outs) or "no output")
    b = found[0]["body"]
    got = [kit.entry_core(e) for e in b.get("entries", [])]
    want = [kit.entry_core(e) for e in remaining][:len(got)]
    ok = (b.get("term") == term and b.get("leader") == p.nid and b.get("prev_index") == prev
          and b.get("prev_term") == prev_term and got == want)
    if not ok:
        p.bad(f"The append_request to member {to} is wrong ({what}). It must have prev {prev}@{prev_term} and entries "
              f"{[kit.fmt_entry(e) for e in remaining]} (or the first few of them).",
              f"term {term}, prev {prev}@{prev_term}, entries {[kit.fmt_entry(e) for e in remaining]}", kit.fmt_body(b))
    return b


def stepped_back(p, outs, to, term, before, log_size, why):
    """After a refusal the leader must send again at once to that member, with a smaller prev_index than the
    message that was refused (`before`). How far it steps back is the learner's choice (see catch_up_limits).
    The entries must be the leader's entries from prev_index + 1 to its last index."""
    found = kit.sends(outs, "append_request", to)
    if len(found) != 1:
        p.bad(f"A refusal from member {to} must make the leader send to it again at once. ({why})",
              f"one append_request to {to}", "; ".join(kit.fmt_out(o) for o in outs) or "no output")
    b = found[0]["body"]
    if not (0 <= b.get("prev_index", -1) < before) or len(b.get("entries", [])) != log_size - b["prev_index"]:
        p.bad(f"The leader must step back after the refusal from member {to}: a new prev_index below {before}, and "
              f"the entries from prev_index + 1 up to the leader's last index {log_size}. ({why})",
              f"prev_index below {before} and {log_size} - prev_index entries", kit.fmt_body(b))
    if b.get("term") != term or b.get("leader") != p.nid:
        p.bad(f"The append_request after a refusal has a wrong term or leader ({why}).", f"term {term}, leader {p.nid}",
              kit.fmt_body(b))
    return b


def leader_directed(ctx):
    p = kit.Probe(ctx, 1, [1, 2, 3])
    e1, e2 = ent(1, "SET", "a", "1", seq=1), ent(1, "SET", "b", "2", seq=2)
    p.expect_append(2, 1, 0, 0, [e1, e2], True)
    term = p.candidate()
    st = p.status()
    outs = p.tick(0)
    # the vote_requests must show the log
    p2 = kit.Probe(ctx, 1, [1, 2, 3])
    p2.expect_append(2, 1, 0, 0, [e1, e2], True)
    _, outs = p2.to_candidate()
    for o in kit.sends(outs, "vote_request"):
        b = o["body"]
        if (b.get("last_index"), b.get("last_term")) != (2, 1):
            p2.bad("The vote_request must show the end of the candidate's log: last_index 2, last_term 1.",
                   "last_index = 2, last_term = 1", f"last_index = {b.get('last_index')}, last_term = {b.get('last_term')}")
    term = p2.status()["term"]
    outs = p2.msg(2, {"kind": "vote_reply", "term": term, "granted": True})
    p2.expect_status(role="leader", term=term, last_index=2)
    check_slice(p2, outs, 2, term, 2, 1, [], "first message after the election, nothing new")
    check_slice(p2, outs, 3, term, 2, 1, [], "first message after the election, nothing new")
    # member 2 does not have the entries: the leader steps back one entry at a time
    outs = p2.msg(2, {"kind": "append_reply", "term": term, "ok": False, "match": 0})
    stepped_back(p2, outs, 2, term, 2, 2, "first refusal, prev 2 was refused")
    if kit.sends(outs, to=3):
        p2.bad("A refusal from member 2 must only make the leader send to member 2 again.")
    outs = p2.msg(2, {"kind": "append_reply", "term": term, "ok": False, "match": 0})
    stepped_back(p2, outs, 2, term, 1, 2, "second refusal")
    p2.msg(2, {"kind": "append_reply", "term": term, "ok": True, "match": 2})
    # a client request is appended and sent at once, each member from what it has
    outs = p2.client("r1", "SET", "k", "v", client="c7", seq=1)
    p2.expect_status(last_index=3)
    new = ent(term, "SET", "k", "v", client="c7", seq=1)
    check_slice(p2, outs, 2, term, 2, 1, [new], "request arrived; member 2 has 2 entries")
    check_slice(p2, outs, 3, term, 2, 1, [new], "request arrived; member 3 has not answered yet")
    p2.msg(2, {"kind": "append_reply", "term": term, "ok": True, "match": 3})
    outs = p2.client("r2", "GET", "k", None, client="c7", seq=2)
    p2.expect_status(last_index=4)
    new2 = ent(term, "GET", "k", None, client="c7", seq=2)
    check_slice(p2, outs, 2, term, 3, term, [new2], "second request; member 2 has 3 entries")
    check_slice(p2, outs, 3, term, 2, 1, [new, new2], "second request; member 3 still has 2 entries")
    outs = p2.client("r3", "ADD", "n", "5", client="c8", seq=1)
    p2.expect_status(last_index=5)
    # a refusal of an older term changes nothing and sends nothing
    outs = p2.msg(3, {"kind": "append_reply", "term": term - 1, "ok": False, "match": 0})
    if kit.sends(outs):
        p2.bad("A failed append_reply of an old term must be ignored.", "no output", "; ".join(kit.fmt_out(o) for o in outs))
    # tracking: a refusal makes it step back from where it was
    outs = p2.msg(3, {"kind": "append_reply", "term": term, "ok": False, "match": 0})
    stepped_back(p2, outs, 3, term, 2, p2.status()["last_index"], "member 3 was sent prev_index 2 and refused")
    # the leader steps down when it sees a higher term
    p2.msg(3, {"kind": "append_reply", "term": term + 3, "ok": False, "match": 0})
    p2.expect_status(role="follower", term=term + 3)


CATCH_UP_ENTRIES = 120   # the leader's log
CATCH_UP_HAS = 100       # member 2 already holds the first 100 of them (same terms)
CATCH_UP_MAX_MESSAGES = 12
CATCH_UP_MAX_ENTRIES = 4 * (CATCH_UP_ENTRIES - CATCH_UP_HAS)
CATCH_UP_FLOOR_MESSAGES = 1                      # one message can carry the missing entries, if its position is known
CATCH_UP_FLOOR_ENTRIES = CATCH_UP_ENTRIES - CATCH_UP_HAS   # only the missing entries need to be sent


def catch_up_limits(ctx):
    """Decision limit: how fast a leader finds the point where a member's log ends, and how much it resends.
    The test plays member 2 with a model that answers every append_request the way the contract says. It
    counts the append_requests the leader sends to member 2 until member 2 has all 120 entries. Two limits:
    at most 12 messages, and at most 4 times the missing entries (20) carried in those messages in total."""
    entries = [ent(1, "SET", f"k{i % 7}", f"v{i}", client="c1", seq=i) for i in range(1, CATCH_UP_ENTRIES + 1)]
    p = kit.Probe(ctx, 1, [1, 2, 3])
    p.expect_append(2, 1, 0, 0, entries, True, why="The node gets 120 entries from leader 2 in term 1.")
    _, outs = p.elect([3])
    member = kit.FollowerModel(2, [1, 2, 3])
    member.append_request({"term": 1, "leader": 2, "prev_index": 0, "prev_term": 0,
                           "entries": entries[:CATCH_UP_HAS], "commit": 0})
    messages, carried = 0, 0
    pending = kit.sends(outs, "append_request", 2)
    while pending:
        body = pending[0]["body"]
        messages += 1
        carried += len(body.get("entries", []))
        if messages > 200:
            p.bad("Member 2 did not catch up after 200 append_requests.", f"{CATCH_UP_ENTRIES} entries in member 2",
                  f"{len(member.log)} entries in member 2")
        outs = p.msg(2, member.append_request(body))
        pending = kit.sends(outs, "append_request", 2)
    kit.report("append_requests to member 2", messages, "messages", CATCH_UP_MAX_MESSAGES, CATCH_UP_FLOOR_MESSAGES)
    kit.report("entries carried to member 2", carried, "entries", CATCH_UP_MAX_ENTRIES, CATCH_UP_FLOOR_ENTRIES)
    if len(member.log) != CATCH_UP_ENTRIES:
        p.bad(f"Member 2 has {len(member.log)} entries after the leader stopped sending, the leader has "
              f"{CATCH_UP_ENTRIES}.", f"{CATCH_UP_ENTRIES} entries", f"{len(member.log)} entries")
    if messages > CATCH_UP_MAX_MESSAGES:
        p.bad(f"Member 2 was {CATCH_UP_ENTRIES - CATCH_UP_HAS} entries behind. Catching it up took {messages} "
              f"append_requests to it, and the limit is {CATCH_UP_MAX_MESSAGES}. Each refusal makes the leader step back, "
              "and how far it steps back each time decides how many messages it needs.",
              f"at most {CATCH_UP_MAX_MESSAGES} append_requests", f"{messages} append_requests")
    if carried > CATCH_UP_MAX_ENTRIES:
        p.bad(f"The append_requests to member 2 carried {carried} entries in total, but member 2 was only missing "
              f"{CATCH_UP_ENTRIES - CATCH_UP_HAS}. The limit is {CATCH_UP_MAX_ENTRIES}, which is 4 times the missing "
              "entries. Sending a long run of entries it already has wastes the network.",
              f"at most {CATCH_UP_MAX_ENTRIES} entries carried", f"{carried} entries carried in {messages} messages")
    return messages, carried


def random_stream(ctx):
    rng = ctx.rng
    ids = [1, 2, 3, 4, 5]
    p = kit.Probe(ctx, 1, ids)
    m = kit.FollowerModel(1, ids)
    serial = 0
    for step in range(220):
        frm = rng.choice([2, 3, 4, 5])
        term = max(1, m.term + rng.choice([-1, 0, 0, 0, 0, 1]))
        if rng.random() < 0.12:
            li, lt = rng.randint(0, 6), rng.randint(0, 4)
            body = {"term": term, "candidate": frm, "last_index": li, "last_term": lt}
            want = m.vote_request(body)
            kit.compare_reply(p, p.vote_request(frm, term, li, lt), want, f"Step {step + 1}: vote_request from {frm}.")
            continue
        n = len(m.log)
        prev = rng.choice([n, n, rng.randint(0, n), min(n + 1, n + rng.randint(0, 1))])
        pt = m.term_at(prev) if prev <= n and rng.random() < 0.8 else rng.randint(0, 3)
        entries, t = [], pt
        for _ in range(rng.choice([0, 1, 1, 2, 3])):
            t = min(term, t + rng.choice([0, 0, 1]))
            if t == 0:
                t = 1
            serial += 1
            entries.append(ent(t, "SET", f"k{serial % 4}", str(serial), client=f"c{frm}", seq=serial))
        body = {"term": term, "leader": frm, "prev_index": prev, "prev_term": pt, "entries": entries, "commit": 0}
        want = m.append_request(body)
        got = p.append(frm, term, prev, pt, entries)
        kit.compare_reply(p, got, want, f"Step {step + 1}: append_request from {frm} (term {term}, prev {prev}@{pt}, "
                                        f"{len(entries)} entries); the node's log had {n} entries.")
        if step % 9 == 0:
            m.check_status(p.status(), f"After step {step + 1}.", p, upto_commit=False)
    m.check_status(p.status(), "At the end.", p, upto_commit=False)
    p.log_matches([e["term"] for e in m.log], frm=2, term=m.term)


def sim_run(ctx, ids, label):
    sim = kit.Sim(ctx, ids)
    for i in ids:
        sim.start(i)
    sim.cfg.update({"loss": 0.1, "dup": 0.1, "dmin": 1, "dmax": 4})
    sim.add_clients(3)
    try:
        for t in range(260):
            sim.tick()
            if t == 100 and sim.leader_now() is not None:
                sim.stop(sim.leader_now())
        sim.cfg.update({"loss": 0.0, "dup": 0.0, "dmin": 1, "dmax": 2})
        for t in range(120):
            sim.tick(new_ops=t < 40)
        leader = sim.leader_now()
        if leader is None:
            sim.bad(f"{label}: no leader after the network became calm.")
        top = sim.status[leader]["last_index"]
        for i in sim.up():
            if i != leader and sim.status[i]["last_index"] < top and sim.status[i]["term"] == sim.status[leader]["term"]:
                sim.bad(f"{label}: member {i} has only {sim.status[i]['last_index']} entries, the leader {leader} has "
                        f"{top}, although the network is calm. The leader must bring every member up to date.")
        lead_sh = sim.shadow[leader]
        for i in sim.up():
            if i == leader:
                continue
            for k in range(min(len(lead_sh), len(sim.shadow[i]))):
                a, b = lead_sh[k], sim.shadow[i][k]
                if a is not None and b is not None and a != b:
                    sim.bad(f"{label}: member {i} has an entry of term {b} at index {k + 1}, the leader has term {a}. "
                            "The members' logs must match the leader's.")
    finally:
        sim.close()


def run(ctx):
    follower_directed(ctx)
    vote_log(ctx)
    leader_directed(ctx)
    catch_up_limits(ctx)
    random_stream(ctx)
    sim_run(ctx, [1, 2, 3], "3 members")
    sim_run(ctx, [1, 2, 3, 4, 5], "5 members")
