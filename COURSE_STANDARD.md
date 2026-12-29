# Course standard

A Crux course is an engineering challenge, not a coding tutorial. A learner may let an AI write the code. What they must do themselves is decide: what to build, what to give up, and how to know that it was the right call.

Lessons stay guided, and they teach the method. A stage that holds a real choice also follows the rules below. `python cli/crux.py validate <course>` checks the ones marked **checked**.

## First principles

The bar is that of the best hardware teams: reason from what the machine allows, not from what others usually do.

- **Know the material.** Name what the work is made of and what one unit costs: a disk sync, a round trip, a byte, a joule. Give a figure with its source, or have the learner measure it on their own machine.
- **Find the floor.** The floor is the least that *any* design could cost, and you can prove it from the figures in the lesson. The learner works it out before writing code. A typical value or a safety margin is not a floor: call it a limit.
- **Measure the gap.** Every cost is shown as a multiple of its floor. The learner explains where the rest goes.
- **Question the requirement.** A limit comes from somebody's need. Ask about one that the learner could really change, and what would follow.
- **Delete before optimising.** Ask what could be left out. It must be something the learner can remove and measure, or something that a later stage removes.
- **Break it.** Push the design until it fails, by running it, and say where and why.

If one of the last three has nothing to say in a stage, the stage is probably not a decision.

## What is a decision

A stage is a decision only when all of this is true:

1. **Two costs pull against each other,** and both are measured. If one design is the best on every cost, the stage has a right answer. Teach the answer, and count its cost if that helps. **Checked:** among the reference and the alternatives, no design may win everywhere.
2. **A working engineer would face it.** Someone in the situation of the lesson would have to choose, and could be wrong.
3. **The designs are different in kind.** Two values of one constant are one design. At least two designs differ in the rule they follow or in who pays.

Do not invent one to fill a quota. Most courses have three to five.

A cost that the lesson names must be measured. If it cannot be, the lesson says so in the same sentence. The same holds for a merit: when one kind of design wins on the measured costs, the lesson says so, and names what the numbers leave out.

## The lesson of a decision stage

These sections, with these names, in this order (**checked**):

1. **The situation.** Who uses it, what they lose when it fails, and the numbers from which every limit follows. Under 150 words.
2. **The idea.** Only what is needed to understand the choice. Message formats, rules and edge cases wait for "Your task".
3. **The decision.** The question, then the designs that work, each with what it spends and saves. All of them pass the tests. Then one line that starts with **Shortcuts that fail:**. The decision starts within the first 450 words (**checked**), and the lesson does not say which design to pick or what any of them scores.
4. **The floor.** What to count and how to reason. The learner does the arithmetic and writes down a prediction. The lesson does not state the result.
5. **The limits.** A table: the cost, the limit, who needs it. Then **Question the requirement.**
6. **Your task.** The full rules, for someone who builds it.
7. **How it is tested.** Including what the test cannot see.
8. **Measure it, then break it.** Compare with the prediction, build a second design, then **Delete.** and **Break it.** The tests print the numbers; the lesson never asks for something they already show.
9. **How real systems decide.** What named tools do and why, with a link to the page or the source file for each claim. Say so when they differ from the choice in this stage.
10. **Common mistakes.**
11. **Explain it back.** Three or four questions about the trade-off, answered with the learner's own numbers.

Write for someone reading a second language: short sentences, everyday words, no figures of speech. A lesson never talks about its own earlier versions. Lines in code blocks are at most 100 characters (**checked**), because longer ones are cut off on a phone.

## Limits

- **Say where it comes from.** Each limit follows from a number in the situation. "4 times" with no reason is not a limit.
- **Count, don't time.** Syncs, messages, bytes, steps, joules. A count is the same on every machine. A clock is allowed only when nothing countable shows the property, and then against a named tool on the same machine.
- **Right first, then cheap.** The test checks the answers, then the costs, and shows every cost even when one is over its limit.
- **Two sizes.** Measure at two sizes at least 10 times apart, or under two different loads. A constant that was tuned to one size must fail at the other.
- **No luck.** Random parts get a fixed start and enough repeats. The same design prints the same number.
- **A useful failure.** The message says which limit, by how much, and what to think about. It never gives the answer.

In a test, `ctx.measure(name, value, unit, floor, limit, think=...)` records a cost, and the runner does the rest. A value below the floor stops the test as a fault of the course.

## The decision record

The learner writes one for each decision, in `decisions/<stage-id>.md`:

```
## Floor
## Chosen
## Rejected
## Why
## When I would change my mind
```

**Floor** and **Chosen**, with the number they expect, come before the first run, so that they are the learner's own thinking and not copied from the result. The stage passes when the tests pass, two designs have been measured, and the record gives a measured number for each. Crux checks that the text is there and that the numbers were measured. It does not judge the choice, and it says so.

## What a course must prove before it ships

- The reference passes every stage.
- Each decision has at least one solution in `alternatives/` that passes with a design different in kind. Its `alternative.json` holds `{"stage": "...", "design": "what is different"}` (**checked**).
- Each decision has at least two solutions in `broken/` that give right answers and miss a limit, marked `"limit": true` in `broken.json` (**checked**). One of them is a near miss: a design that a careful person could believe in.
- All of these give the same verdict with three different seeds (**checked**).
- No test depends on a server that we do not control.
- Every number in a lesson was measured or has a source, and every claim about another tool was read in that tool's own documentation or code.
- Hints are questions. No hint, lesson or failure message contains the answer.
- When a rule changes, the lesson, the test and `CONTRACT.md` change together. Stages that share a situation share its numbers.

## The model

The crash-proof database is the model. Read [stage 6](courses/crash-db/stages/06-compact.md) and [stage 10](courses/crash-db/stages/10-replicate.md) before writing a decision. Stage 5 of that course shows the other case: one design is best, so the lesson teaches it, counts its cost and explains why there is nothing to choose.
