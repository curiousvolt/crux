# Course standard

A Crux course is an engineering challenge, not a coding tutorial. A learner may let an AI write the code. What they must do themselves is decide: what to build, what to give up, and how to know it was the right call.

Lessons stay guided: they teach the method. On top of that, the stages that carry a real choice must meet the rules below.

## Which stages need a decision

A stage needs one when a working engineer would have to choose, and the choices cost different things. A stage that only introduces an idea does not, and must not invent one. A course needs at least one decision stage for every three stages.

## What a decision stage contains

In this order:

1. **The situation.** A concrete case with numbers: who uses the system, what load it takes, what goes wrong if it fails.
2. **The idea.** The guided explanation.
3. **The decision.** At least two designs that would really work, what each costs, and no statement of which to pick.
4. **The limits.** What the test measures, and the number to beat.
5. **Measure it.** A command the learner runs to see their own numbers before and after a change.
6. **How real systems decide.** What named tools do and why, with a link for every claim.
7. **Explain it back.** Questions about the trade-off, not about the code.

## Limits

- Count, don't time, whenever possible: disk syncs, bytes written, size on disk, messages sent, records replayed. A count gives the same answer on every machine.
- A wall-clock limit is allowed only when nothing countable shows the property. It compares against a named tool on the same machine, never a fixed number of seconds.
- At least two different designs must pass. If only one can, it is a specification, not a decision.
- The obvious shortcut must fail, and the failure message says which limit was missed, by how much, and what to think about. It does not give the answer.

## The decision record

Each decision stage has a record the learner writes in `decisions/<stage-id>.md`:

```
## Chosen
## Rejected
## Why, with a number I measured
## When I would change my mind
```

`crux test` passes a decision stage only when the tests pass and all four parts are filled in. The check is that they are filled, not that the reasoning is right; it must say so. Cruxie may question the reasoning when a key is set up, and never decides pass or fail.

## No issues: what a course must prove before it ships

- The reference solution passes every stage.
- Every limit has a second, differently designed solution that passes (`alternatives/`) and a shortcut that fails (`broken/`).
- Every `broken/` solution fails every time, not by chance. A race is tested by forcing it: slow one side down, or control the order.
- No test depends on a download from a server we do not control while it runs.
- Every number in a lesson was measured, and every claim about another tool was read in its source.
- Hints are questions. No hint or lesson contains the code.

## Rollout

The crash-proof database is the pilot. The other courses change after it has been reviewed.
