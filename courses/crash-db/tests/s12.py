"""Stage 12: restart. Term, vote and log are on disk before any output that depends on them."""
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import kit  # noqa: E402
from kit import ent  # noqa: E402
from crux_test import Fail  # noqa: E402


class Cut:
    """A Probe on a folder with a sync log, and a way to cut the power."""

    def __init__(self, ctx, nid, ids, tag):
        self.base = ctx.tmp / tag
        self.base.mkdir(parents=True, exist_ok=True)
        self.sync_log = self.base / "sync.log"
        env = kit.fault_env(self.sync_log, seed=ctx.rng.randrange(1, 1 << 30))
        self.p = kit.Probe(ctx, nid, ids, folder=self.base / "node", env=env)

    def cut(self):
        self.p.node.kill()
        kit.power_cut(self.p.folder, self.sync_log)
        self.p.trace.add("(power cut, the node is started again)")
        self.p.restart()
        return self.p


def directed(ctx):
    # a vote that was given is not forgotten
    c = Cut(ctx, 1, [1, 2, 3], "vote")
    p = c.p
    if not p.vote_request(2, 5).get("granted"):
        p.bad("Member 2 asked for a vote in term 5; it must be granted.")
    p = c.cut()
    p.expect_status(role="follower", term=5, leader=None, commit=0, last_index=0)
    if p.vote_request(3, 5).get("granted"):
        p.bad("The node granted its vote to member 2 in term 5 and then lost power. After the restart member 3 asked "
              "in term 5 and got the vote too: the vote was forgotten, so two leaders of term 5 could exist.",
              "granted = False", "granted = True")
    if not p.vote_request(2, 5).get("granted"):
        p.bad("Member 2 asked again in term 5 after the restart; the node voted for it, so it must grant again.")
    # a new term seen in an answer is not forgotten
    c = Cut(ctx, 1, [1, 2, 3], "term")
    p = c.p
    p.expect_append(2, 9, 0, 0, [], True)
    p = c.cut()
    p.expect_status(term=9, role="follower", leader=None)
    body = p.append(3, 8, 0, 0, [])
    if body.get("ok") or body.get("term") != 9:
        p.bad("After a power cut the node forgot term 9: an append_request of term 8 was not refused with term 9.",
              "ok false, term 9", kit.fmt_body(body))
    # its own vote as a candidate is not forgotten
    c = Cut(ctx, 1, [1, 2, 3], "self")
    p = c.p
    term = p.candidate()
    p = c.cut()
    p.expect_status(role="follower", commit=0)
    st = p.status()
    if st["term"] < term:
        p.bad(f"The node started an election in term {term} and lost power. After the restart it is in term {st['term']}.",
              f"term >= {term}", f"term = {st['term']}")
    if p.vote_request(2, term).get("granted") and st["term"] == term:
        p.bad(f"The node voted for itself in term {term}. After a restart it granted a vote to member 2 in the same term.",
              "granted = False", "granted = True")
    # the log, a conflict and the replacement
    c = Cut(ctx, 3, [1, 2, 3], "log")
    p = c.p
    a, b, d = ent(1, "SET", "a", "1", seq=1), ent(1, "ADD", "n", "5", seq=2), ent(1, "ADD", "n", "3", seq=3)
    p.expect_append(2, 1, 0, 0, [a, b, d], True, commit=3)
    p = c.cut()
    p.expect_status(commit=0, role="follower", last_index=3)
    p.log_matches([1, 1, 1])
    x = ent(2, "SET", "x", "9", seq=4)
    p.expect_append(1, 2, 1, 1, [x], True)
    p.log_matches([1, 2])
    p = c.cut()
    p.log_matches([1, 2])
    p.expect_append(1, 2, 0, 0, [a, x, ent(2, seq=5)], True)
    p = c.cut()
    p.log_matches([1, 2, 2])
    # commit starts at 0 and is learned again; the state machine is rebuilt from the log
    c = Cut(ctx, 1, [1, 2, 3], "machine")
    p = c.p
    p.expect_append(2, 1, 0, 0, [ent(1, "SET", "a", "5", seq=1), ent(1, "ADD", "a", "3", seq=2)], True, commit=2)
    p.expect_status(commit=2)
    p = c.cut()
    p.expect_status(commit=0, role="follower")
    term, _ = p.elect([2])
    p.msg(2, {"kind": "append_reply", "term": term, "ok": True, "match": 2})
    p.client("g1", "GET", "a", None, client="c1", seq=3)
    outs = p.msg(2, {"kind": "append_reply", "term": term, "ok": True, "match": 3})
    got = [(r["id"], r["ok"], r.get("value")) for r in kit.replies(outs)]
    if got != [("g1", True, "8")]:
        p.bad("After a restart the node became leader and a GET was committed. Earlier committed commands (SET a 5, "
              "ADD a 3) must be applied exactly once each, so the value is 8.", "reply g1 ok, value '8'", f"{got}")
    p = c.cut()
    p.expect_status(commit=0, role="follower", last_index=3)
    # a leader's own entries were on disk before it sent them
    c = Cut(ctx, 1, [1, 2, 3], "leader")
    p = c.p
    term, _ = p.elect([2])
    p.client("r1", "SET", "k", "v", client="c1", seq=1)
    p = c.cut()
    p.expect_status(role="follower", last_index=1, commit=0)
    p.log_matches([term])


def gen_script(rng, ids, n):
    """Messages that are all answered: (frm, body) pairs, made against a model so they are often valid."""
    model = kit.FollowerModel(1, ids)
    script, serial = [], 0
    for _ in range(n):
        frm = rng.choice([i for i in ids if i != 1])
        term = max(1, model.term + rng.choice([-1, 0, 0, 1, 1]))
        if rng.random() < 0.3:
            body = {"kind": "vote_request", "term": term, "candidate": frm, "last_index": rng.randint(0, 4),
                    "last_term": rng.randint(0, 3)}
            model.vote_request(body)
        else:
            nlog = len(model.log)
            prev = rng.choice([nlog, nlog, rng.randint(0, nlog)])
            pt = model.term_at(prev)
            entries, t = [], pt
            for _ in range(rng.choice([0, 1, 2, 3])):
                t = min(term, max(1, t + rng.choice([0, 0, 1])))
                serial += 1
                entries.append(ent(t, "SET", f"k{serial % 3}", str(serial), client=f"c{frm}", seq=serial))
            body = {"kind": "append_request", "term": term, "leader": frm, "prev_index": prev, "prev_term": pt,
                    "entries": entries, "commit": rng.randint(0, 3)}
            model.append_request(body)
        script.append((frm, body))
    return script


def model_step(model, body):
    return model.vote_request(body) if body["kind"] == "vote_request" else model.append_request(body)


def matrix_case(ctx, tag, script, ids, crash_at, when):
    base = ctx.tmp / tag
    base.mkdir(parents=True)
    sync_log = base / "sync.log"
    folder = base / "node"
    trace = kit.Trace()
    models = [kit.FollowerModel(1, ids)]
    for frm, body in script:
        m = models[-1].copy()
        model_step(m, body)
        models.append(m)
    node = kit.Node(ctx, 1, ids, folder, trace, env=kit.fault_env(sync_log, crash_at, when, seed=1), allow_death=True)
    done = 0
    if not node.dead:
        for frm, body in script:
            outs, finished = node.feed({"type": "message", "from": frm, "body": body}, allow_death=True)
            if not finished:
                break
            reply = kit.sends(outs)
            want = model_step(models[done].copy(), body)
            if len(reply) != 1 or reply[0]["body"] != want and not _same(reply[0]["body"], want):
                raise Fail(trace.note("Before the crash a reply was wrong."), kit.fmt_body(want),
                           "; ".join(kit.fmt_out(o) for o in outs) or "no output")
            done += 1
    node.kill()
    kit.power_cut(folder, sync_log)
    trace.add(f"(stopped {when} disk step {crash_at} after {done} answered messages; power cut; started again)")
    alive = [models[done].copy()] + ([models[done + 1].copy()] if done < len(script) else [])
    first = done
    node = kit.Node(ctx, 1, ids, folder, trace)
    for m in alive:
        m.restart()
    st = node.status()
    alive = [m for m in alive if (m.term, len(m.log), m.commit) == (st["term"], st["last_index"], st["commit"])
             and st["role"] == "follower"]
    if not alive:
        raise Fail(trace.note(f"A node was stopped {when} disk step {crash_at} after it had answered {done} messages, "
                              "and the power was cut. After the restart its state is not what it had confirmed."),
                   f"term {models[done].term}, {len(models[done].log)} entries, commit 0"
                   + (f" (or, if the next message had been handled: term {models[done + 1].term}, "
                      f"{len(models[done + 1].log)} entries)" if done < len(script) else ""),
                   f"term {st['term']}, {st['last_index']} entries, commit {st['commit']}, role {st['role']}")
    start = done if len(alive) else done
    # continue with the remaining messages; every still possible state must be explained
    for i in range(first, len(script)):
        frm, body = script[i]
        outs = node.message(frm, body)
        reply = kit.sends(outs)
        survivors = []
        for m in alive:
            want = model_step(m, body)
            if len(reply) == 1 and _same(reply[0]["body"], want):
                survivors.append(m)
        if not survivors:
            wants = []
            for m in alive:
                wants.append(kit.fmt_body(model_step(m.copy(), body)))
            raise Fail(trace.note("After the restart a reply differs from what a member with the state it had confirmed "
                                  "would send (it forgot a vote, a term or a log entry)."), " or ".join(wants),
                       "; ".join(kit.fmt_out(o) for o in outs) or "no output")
        alive = survivors
    node.kill()
    shutil.rmtree(base, ignore_errors=True)


def _same(got, want):
    return all(got.get(k) == v for k, v in want.items())


def matrix(ctx):
    ids = [1, 2, 3]
    script = gen_script(ctx.rng, ids, 11)
    base = ctx.tmp / "dry"
    base.mkdir()
    node = kit.Node(ctx, 1, ids, base / "node", env=kit.fault_env(base / "sync.log"))
    for frm, body in script:
        node.message(frm, body)
    total = kit.disk_steps(base / "sync.log")
    node.kill()
    if total == 0:
        raise Fail("Your node never called `os.fsync`, so after a power cut its term, vote and log are gone. Sync them "
                   "before you send the answer that depends on them.")
    cases = [(n, w) for n in range(1, total + 1) for w in ("before", "after")]
    kit.parallel([lambda n=n, w=w: matrix_case(ctx, f"m{n}{w}", script, ids, n, w) for n, w in cases], workers=12)


def random_restarts(ctx):
    rng = ctx.rng
    ids = [1, 2, 3, 4, 5]
    c = Cut(ctx, 1, ids, "random")
    p = c.p
    model = kit.FollowerModel(1, ids)
    script = gen_script(rng, ids, 60)
    for i, (frm, body) in enumerate(script):
        outs = p.msg(frm, body)
        want = model_step(model, body)
        got = kit.sends(outs)
        if len(got) != 1 or not _same(got[0]["body"], want):
            p.bad(f"Step {i + 1}: the reply to a {body['kind']} from member {frm} was wrong.", kit.fmt_body(want),
                  "; ".join(kit.fmt_out(o) for o in outs) or "no output")
        if rng.random() < 0.2:
            p = c.cut()
            model.restart()
            model.check_status(p.status(), f"After a power cut following step {i + 1}.", p)


def run(ctx):
    directed(ctx)
    random_restarts(ctx)
    matrix(ctx)
