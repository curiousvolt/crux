## What you are building

In stage 7 your member asks for votes. Now it learns to answer them. It must answer carefully, because the votes decide who leads, and a wrong vote can lead to two leaders or to a leader that has lost data. This stage is about three small rules for voting and one rule for what to do when you meet a newer term.

Stage 7 stays as it is: timeouts, elections, `status`, refusing clients.

## The idea

A vote request says: "I am candidate C in term T. My log ends at entry I, which was written in term L. Vote for me." The member that receives it must say yes or no. Why not always yes? Think of two failures.

**Two leaders in one term.** Suppose a member says yes to everyone. Candidates 1 and 3 both ask in term 5. Member 2 says yes to both. Member 1 gets votes from 1 and 2, member 3 gets votes from 3 and 2. Both think they won, in the same term, and both start giving orders. The copies then disagree. The fix: **each member votes at most once per term.** With three members, a winner needs 2 votes, and a member has only one vote to give, so two winners in one term are impossible.

**A leader that is behind.** Suppose member 3 was cut off for a while and missed some changes. If it wins, it may force the others to drop entries that clients were already told were safe. The fix: **a member refuses a candidate whose log is older than its own.** Logs are compared by the pair (term of the last entry, number of entries). A candidate is at least as up to date if its last term is higher, or the last terms are equal and its log is at least as long. You can write this as comparing two pairs of numbers.

Your own log is always empty in this stage, so every candidate passes the check. Write the check now anyway. In stage 10 your log gets entries and the check starts to matter.

The third rule is about terms. Terms only go up, and a term is a promise about the past. So when a member receives **any** message with a term higher than its own, it learns that it is behind. It must then take that term, forget whom it voted for (the vote belonged to the older term), and become a follower. This is true for every kind of message. A stale leader or candidate that sees a higher term steps down at once.

Here is a real exchange. The member is member 2 of 3, a follower in term 0. Each line below is a line sent to it, followed by what it printed:

```
IN  {"type": "message", "from": 1, "body": {"kind": "vote_request", "term": 1, "candidate": 1, "last_index": 0, "last_term": 0}}
OUT {"type": "send", "to": 1, "body": {"kind": "vote_reply", "term": 1, "granted": true}}
```

Candidate 1 asked in term 1 and got a yes. The same request again (a repeat, as the network may do) gets the same answer, because the vote is already for candidate 1:

```
OUT {"type": "send", "to": 1, "body": {"kind": "vote_reply", "term": 1, "granted": true}}
```

Now candidate 3 asks in the same term 1. This member has used its vote:

```
IN  {"type": "message", "from": 3, "body": {"kind": "vote_request", "term": 1, "candidate": 3, "last_index": 0, "last_term": 0}}
OUT {"type": "send", "to": 3, "body": {"kind": "vote_reply", "term": 1, "granted": false}}
```

Then candidate 3 asks again in term 2. The term is higher, so the member moves to term 2 and the old vote no longer counts:

```
IN  {"type": "message", "from": 3, "body": {"kind": "vote_request", "term": 2, "candidate": 3, "last_index": 0, "last_term": 0}}
OUT {"type": "send", "to": 3, "body": {"kind": "vote_reply", "term": 2, "granted": true}}
```

Last, a late copy of candidate 1's term 1 request arrives. It is old, so the answer is no, and the reply carries the member's own term, 2, which tells candidate 1 that it is behind:

```
OUT {"type": "send", "to": 1, "body": {"kind": "vote_reply", "term": 2, "granted": false}}
```

A `status` now gives `"role": "follower", "term": 2, "leader": null`.

## Your task

Handle `{"type": "message", "from": N, "body": {...}}` lines. The reply format is `{"type": "send", "to": FROM, "body": {"kind": "vote_reply", "term": YOURTERM, "granted": true or false}}`, where `YOURTERM` is the member's term after the first rule below.

1. Any message is looked at first for its term. If `body.term` is higher than the member's term, the member takes that term, forgets its vote, and becomes a follower with no known leader.
2. Every `vote_request` gets a `vote_reply`, yes or no.
3. A vote is granted only when all of these hold: the request's term is the member's current term, the member has not voted for someone else in this term, and the candidate's log is at least as up to date as the member's.
4. When a vote is granted, the vote is remembered and the waiting time starts again with a new random value from 12 to 20. A repeated request from the candidate already chosen is granted again.
5. A member that has started its own election has voted for itself, so it refuses others in that term.
6. Other kinds of message can be ignored for now, after the first rule.

## How it is tested

The test sends vote requests and checks each reply: the grant, the term in the reply, the refusal of a second candidate in the same term, the grant to the same candidate again, and the effect of a higher term on `status`. It sends repeats and out-of-order terms, and checks that the election timer is restarted when you grant. The earlier stages are run first, so stage 7 must still pass.

## Common mistakes

- Forgetting to forget the vote when the term goes up. Then the member can never vote again.
- Checking the term of the request against the old term instead of the new one.
- Granting to a second candidate in the same term.
- Refusing a repeat from the candidate you already chose.
- Answering a refused request with nothing. A reply is always needed.
- Not restarting the timer on a grant, so the member stands up itself too soon.

## How real systems do it

The rule that a node votes once per term is what stops two leaders from being elected in the same term. The rule about the log is what stops a member that missed committed entries from becoming leader and erasing them. Raft's paper calls this the election restriction. Real systems add the same two checks to every election, so a faulty or lagging member cannot lead. The cost is that a member with stale data cannot win, even if it is the only one still alive, which is the right choice when safety matters more than speed.

## Explain it back

What goes wrong if a member votes twice in one term? What goes wrong if it votes for a candidate with a shorter log? Why does the rule about the log protect committed data, and what would a real cluster lose without it?
