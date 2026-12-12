"""Stage 14: chaos. Lost, late, repeated and reordered messages, splits, kills and power cuts; then calm."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import kit  # noqa: E402
from kit import ent  # noqa: E402


def deposed_leader(ctx):
    """A leader that lost its place must not confirm a request whose entry was replaced by another leader's."""
    p = kit.Probe(ctx, 1, [1, 2, 3])
    term, _ = p.elect([2])
    p.client("w1", "ADD", "x", "5", client="c1", seq=1)
    p.client("w2", "GET", "x", None, client="c2", seq=1)
    p.expect_status(last_index=2)
    seen = []
    # member 3 won term+1 and its log holds other commands at the same indexes
    other = [ent(term + 1, "ADD", "x", "7", client="c9", seq=1), ent(term + 1, "SET", "y", "1", client="c9", seq=2)]
    seen += p.msg(3, {"kind": "append_request", "term": term + 1, "leader": 3, "prev_index": 0, "prev_term": 0,
                      "entries": other, "commit": 0})
    seen += p.msg(3, {"kind": "append_request", "term": term + 1, "leader": 3, "prev_index": 2, "prev_term": term + 1,
                      "entries": [], "commit": 2})
    p.expect_status(role="follower", commit=2, last_index=2)
    for r in kit.replies(seen):
        if r["ok"]:
            p.bad("The node was leader and had requests w1 and w2 waiting. Another leader replaced those entries and "
                  "committed its own. The node must not answer w1 or w2 with ok true now: those requests did not "
                  "happen (answer ok false or not at all).", "no ok true answers", kit.fmt_out(r))


def run(ctx):
    deposed_leader(ctx)
    kit.chaos_run(ctx, [1, 2, 3], "3 members", 600, loss=0.2, dup=0.15, dmax=8, kill_rate=0.03, power=True,
                  split_rate=0.03, isolate_rate=0.06, crash_steps=True, clients=6, per_client=14)
    kit.chaos_run(ctx, [1, 2, 3, 4, 5], "5 members", 480, loss=0.2, dup=0.15, dmax=8, kill_rate=0.04, power=True,
                  split_rate=0.04, isolate_rate=0.07, crash_steps=True, clients=6, per_client=12)
