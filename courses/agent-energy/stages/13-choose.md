## What you are building

You have energy for each design and, from stage 12, a success rate with a range. How do you pick one? The tempting answer is to blend the two into a single score, such as energy divided by rate or a weighted sum. The weights hide a choice that only you can make.

In this last stage your program does two clear things. It removes the designs that lose to another on both counts. Then, among the rest, it picks the cheapest one that reaches a **target** you set, and says whether the evidence is firm enough. This finishes the project.

**The success rates used here are invented.** The numbers in `data/results.txt` are examples to practise on, not measurements of any real system.

## The idea

### One design beats another

Take two designs. Design A **beats** design B when all of these hold:

- A's joules are no higher than B's.
- A's rate is no lower than B's.
- At least one of the two is strictly better.

If A beats B there is no reason to choose B: A is as cheap and as good, and better in at least one way. A design that nothing beats is worth keeping in the discussion. Two designs with exactly the same joules and rate do not beat each other, so both stay.

In the sample data the manager costs more than three parallel agents and succeeds less often, so the three agents beat the manager. The manager drops out. The three that remain are solo (cheap, rate 0.5), three-parallel (rate 0.8) and the debate (dearest, rate 0.9). None beats another, because each gains in rate what it loses in energy. This is the real choice.

### A target, not a blend

A blend such as `joules / rate` forces a trade-off you did not choose. A **target** states it plainly: "I need at least this success rate." Then the question is easy. Among designs that reach the target, take the cheapest.

The target is a number from 0 to 1. A design reaches it when its `rate` is at least the target.

### Is the pick safe?

The rate is only a measurement from a small sample. A design with rate 0.9 may in truth be 0.70. So after picking, ask: is even the bottom of its range, the `low` from stage 12, at or above the target? If so, the pick is **sure**. If not, the design reached the target on this sample but we cannot be confident it truly does. The honest answer is then no. Either test more tasks, which narrows the range, or accept the doubt.

## Your task

Add the command

```
python main.py choose TARGET RESULTS
```

`TARGET` is a number from 0 to 1. `RESULTS` is the file of stage 12. Print, in this order:

1. A line `keep name` for each design that no other design beats, lowest joules first. If two have the same joules, put the higher rate first.
2. A line `pick name`: among all designs whose rate is at least TARGET, the one with the lowest joules. On equal joules take the higher rate. If still equal, either is accepted. Consider all designs here, not only the kept ones. If none reach the target, print `pick none`.
3. A line `sure yes` if the picked design's `low` is at least TARGET, otherwise `sure no`. For `pick none`, print `sure no`.

With the sample file:

```
python main.py choose 0.8 results.txt
keep solo
keep three-parallel
keep debate-of-three
pick three-parallel
sure no
```

The three parallel agents reach 0.8 at the least energy, but their `low` is 0.584, so we are not sure. With target 0.25 the output is `pick solo` and `sure yes`, because solo's `low` is 0.299. With target 0.95 it is `pick none` and `sure no`.

Reuse the stage 12 reader and the range function. Write the beating test as a small function of two designs.

## How it is tested

The test gives your command several targets and results files and compares each printed line. The `keep` lines follow the beating rule above, including equal designs, and a design with rate equal to the target reaches it. Where designs tie exactly, either order is accepted.

## Using it on your own plan

You now have a full chain. Here is how to use it on a real plan.

1. Copy `data/plan.json`. Set `shape` to the sizes of your own task. Add designs with names without spaces, and change `agents`, `rounds` and `message`. Try more agents to see how fast energy grows.
2. Choose `batch` from your table. It must be a line in the table, so add lines if you have measured your own GPU with stages 1 and 5.
3. Run `compare` for energy.
4. Run your design on marked tasks, write a `results.txt` with real counts and the mean energy, and run `quality` and `choose` with the target you need.

### What this does and does not tell you

It tells you which designs are worth considering at a given target, on the assumptions you wrote down: token sizes, our simple team designs, a GPU's rates and a batch table. It does not tell you the true energy of your system. The rates came from one model on particular cards, cover GPU energy only, and say nothing about Claude or other hosted models. The ranking is as good as your marked tasks. A target met on 20 tasks is only a hint, and the energy per correct answer assumes you can retry until right and can tell when an answer is right.

## Common mistakes

- Treating equal designs as beating each other, so both disappear.
- Forgetting `sure no` when nothing reaches the target.
- Comparing the target to `high` instead of `low`.
- Sorting `keep` lines by rate instead of by joules.

## Explain it back

Why is "the cheapest design that reaches a stated target" a more honest choice than ranking by one blended score? What do you give up by choosing a target?

## Going further

You are done with the tested part. The ideas below are not tested. Each one is a real limit of this project, and a good answer when someone asks "what would you do next?" Pick one, find out where you could run it, and write down what you measured.

**A second GPU.** Your rates come from one GPU. Measure again on another one and check whether the same law holds with different rates. Free places to try: Google Colab and Kaggle notebooks both offer a free GPU for limited hours. Check the current limits first. NVIDIA GPUs report power through `nvidia-smi`, so the same method works.

**Check predictions you did not fit on.** Keep some measured tasks aside before you fit, then predict their energy and report the error with a range. This is the honest test of the law.

**Compare with published numbers.** The [Intelligence per Watt](https://arxiv.org/abs/2511.07885) study published energy and accuracy for many local models. Check whether your rates predict their numbers for a model you can also run.

**Predict before you run.** Choose a new agent design, predict its energy with your calculator, then run it and measure. Report how far off you were. A prediction made before the measurement is worth more than a fit made after.

**A different kind of machine.** Apple Silicon Macs report power with `powermetrics`, and some laptops report CPU energy through RAPL on Linux. Find out whether the three rates still separate there.
