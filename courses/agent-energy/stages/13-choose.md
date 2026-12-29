## The situation

Your service runs the design `solo`, at 6,621 J for each task. Your team has 50 ideas a year for a better design, such as the debate at 25,731 J. In this story 40 of them solve no more tasks than before and only cost energy. The other 10 solve 20 more tasks in 100.

- **Mistakes.** The company can live with two or three useless designs a year that are used by mistake, **6 in 100**. It can miss two or three good ones, **25 in 100**.
- **Energy.** There are 120 megajoules a year for testing. That is **2.4 MJ for an idea**.
- **Time.** Tests run at night, and a person marks the answers in the morning. A new idea comes every week, so a test may take **6 nights**.

These numbers are invented, like all success rates in this course.

## The idea

A higher rate on a small test can be luck. To compare two designs, give both the **same tasks**. If both are right, or both are wrong, the task says nothing about which is better. Only the tasks where they differ count: some that only the new design solves, some that only the old one solves.

If the new design is no better, each of these is like a coin toss. After n tosses, luck alone gives a lead of about the square root of n. A lead must be clearly larger than that before you believe it.

One task costs 32,352 J, because both designs run. And every time you look at the marks and may stop, luck gets another chance.

## The decision

When do you stop testing? These rules all work:

- **Decide the number beforehand.** Run that many tasks, look once, and decide. One night and easy to explain. Clear ideas cost as much as doubtful ones.
- **Few looks and a strict line.** Look at a few fixed moments, ask for a large lead, and give up early on ideas that show nothing.
- **Keep a score.** Each task that only the new design solves raises it, each that only the old one solves lowers it. Stop at a high line or at a low one. Clear ideas end early, doubtful ones take more nights.

**Shortcuts that fail:** looking after every few tasks and stopping as soon as the 95 percent range of stage 12 is on the good side; testing 20 tasks; and going on by one task a night.

## The floor

**Nights.** At least one.

**Energy.** A task can only tell you so much. Take the chances of the three results for a useless design, and for one that gains 20 points:

| | only the new one | only the old one | no difference |
|---|---|---|---|
| Useless | 0.15 | 0.15 | 0.70 |
| 20 points better | 0.30 | 0.10 | 0.60 |

What one task tells you about a better design is the sum of `p * ln(p / q)` over the three results. Here p is the chance in its own row, q the chance in the other row, and `ln` is `math.log`. It is a small number.

There is a proof that the average number of tasks, times what one task tells, is never below what the decision needs, whatever your rule is ([Agrawal and Ramdas, in the proof of Lemma 3.4](https://arxiv.org/html/2504.19952v1)). With the two limits on mistakes, the decision needs 1.56 for better designs. For useless ones it needs 1.09, and p and q change places.

How many tasks is that, and how many megajoules? Then predict your own design: how many tasks will it need for a useless idea, and how many for a better one?

## The limits

| Cost | Limit | Who needs it |
|---|---|---|
| Useless designs that are shipped | 6 in 100 | the company, which pays for their energy on every task |
| Better designs that are missed | 25 in 100 | the users, who would get more right answers |
| Energy for an idea, average for each kind of idea | 2.4 MJ | the budget of 120 MJ a year |
| Nights, average for each kind of idea | 6 | the team, which has a new idea every week |

**Question the requirement.** The first limit is strict because a shipped design stays. What if you could go back to the old one after a week? Which limit would you move, and what would you do with the energy you save?

## Your task

**1.** `python main.py choose TARGET RESULTS` picks from finished tests. `RESULTS` is the file of stage 12, and `TARGET` is a rate from 0 to 1. Print, in this order:

- `keep NAME` for each design that no other design beats, lowest joules first. A design beats another when its joules are no higher, its rate is no lower, and at least one of the two is better. Equal designs do not beat each other.
- `pick NAME` for the cheapest design whose rate is at least TARGET, or `pick none`. On equal joules, take the higher rate.
- `sure yes` when the `low` of the picked design, from stage 12, is at least TARGET. In all other cases `sure no`.

Run it on `data/results.txt` with a few targets. How often is the answer `sure no`?

**2.** `python main.py trial COUNTS` is your design. Each line of `COUNTS` is one idea in the middle of its test, with three whole numbers: the tasks run so far, those that only the new design solved, and those that only the old one solved.

```
tasks new_only old_only
```

Print one line for each: `ship`, `stay` (with the old design), or `test N` for N more tasks tonight.

- The test set has 200 tasks. After 200, you must decide.
- `0 0 0` is an idea before its first night, so the answer is `test N`.
- The answer depends only on the three numbers.

## How it is tested

The test compares `choose` with the right answers. Then it asks `trial` what it does after 200 tasks with a very clear result. After that it follows every way a test can go, night by night, with its exact chance. So there is no luck in the numbers. It does this for useless ideas, for a gain of 20 points, and for a gain of 40 points, where 45 tasks in 100 are solved only by the new design and 5 only by the old one. Each of the three kinds must stay within the limits for energy and nights by itself.

What the test cannot see: whether your tasks are like the ones your users bring, and whether the marks are right.

## Measure it, then break it

Run the tests and compare them with your prediction. Then build another rule, not only another number. The record needs the costs of two designs.

**Delete.** If your rule can stop early with `stay`, take that part out and run again. Whose energy changes most, and which mistakes become rarer?

**Break it.** Look more often without changing the line, until a limit stops you. How often did you look at that point?

Now use the whole tool on a plan of your own: your sizes in `data/plan.json`, then `compare`, a real test, `quality`, `trial` and `choose`. The rates still come from one model on certain cards, and they say nothing about Claude or other hosted models.

## How real systems decide

- **Evan Miller**, who writes about tests of web pages, asks you to fix the number beforehand. If you look ten times and stop at the first good result, you must ask for 1 percent at each look to have a true error of 5 percent ([How Not To Run an A/B Test](https://www.evanmiller.org/how-not-to-run-an-ab-test.html)).
- **Stockfish**, the chess program, tests each change in games against the old version. The number of games is not fixed. A test ends when its score passes an upper or a lower line ([Fishtest FAQ](https://github.com/official-stockfish/fishtest/wiki/Fishtest-faq)).
- **Anthropic** began with about 20 questions for its research system, because early changes had large effects that a few cases could show ([Anthropic: multi-agent research system](https://www.anthropic.com/research/multi-agent-research-system)). Your limits here ask for smaller gains as well.

## Common mistakes

- Comparing TARGET with `high`, or with the rate, for `sure yes`.
- Letting two equal designs beat each other, so that both disappear.
- Counting tasks that both designs solved as wins for the new one.
- Dividing by zero when the designs have not differed yet.

## Explain it back

1. How many times the floor does a useless idea cost in each of your designs? What do you get for the rest?
2. Looking after every 10 tasks, with a line that is right 95 times in 100, ships more useless designs than 5 in 100. Explain that to someone who has not read this page.
3. Marking becomes automatic, so a look no longer costs a night. Which design would you choose then?
4. Your winner was the best of 50 ideas on the same 200 tasks. Why will its rate with real users probably be lower?
