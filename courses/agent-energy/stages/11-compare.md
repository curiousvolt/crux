## What you are building

All the pieces now exist. In this stage you join them. Given a plan that lists several designs, your program works out the calls of each, prices them with the cache rates and the batch size, and prints a ranking from cheapest to dearest. This is the calculator the course set out to make, for energy.

## The idea

### One plan, many designs

A PLAN file holds the batch size, one shape for the task and a list of named designs:

```
{"batch": 1,
 "shape": {"prompt": 2000, "steps": 5, "step_tokens": 150, "tool_tokens": 800, "answer_tokens": 400},
 "designs": [
   {"name": "solo", "topology": "single"},
   {"name": "three-parallel", "topology": "parallel", "agents": 3},
   {"name": "manager-of-three", "topology": "manager", "agents": 3, "rounds": 1, "message": 200},
   {"name": "debate-of-three", "topology": "debate", "agents": 3, "rounds": 2, "message": 200}
 ]}
```

Every design uses the plan's shape. A design supplies its own topology and, if needed, `agents`, `rounds` and `message`. The sample is `data/plan.json`.

### What to put together

For each design:

1. Get its calls with your stage 9 function, using the plan's shape.
2. Price them with your stage 10 function: cache rates, the batch table and the plan's `batch`.
3. Count the calls, and add up all tokens.

You already have every piece. Your job is to call them in the right order, not to write new maths. If your earlier code is mixed up with reading files and printing, this is the stage where you will be glad you made it into functions.

## Your task

Add the command

```
python main.py compare RATES TABLE PLAN
```

Print one line per design, cheapest first:

```
name calls tokens joules wh times
```

- `name`: the design's name. Names have no spaces.
- `calls`: the number of calls.
- `tokens`: the sum of `new + hit + C` over all calls.
- `joules`: the total energy of the task.
- `wh`: `joules / 3600`.
- `times`: `joules` divided by the cheapest design's joules, so the cheapest prints 1.0.

If two designs have exactly the same joules, either order is accepted.

If the plan's batch is not in the table, exit with a nonzero code, as in stage 10.

With the sample files and batch 1 the output is:

```
solo 6 27400 6621.19125 1.8392197916666666 1.0
three-parallel 19 85800 22171.09375 6.158637152777778 3.348505263308925
manager-of-three 20 92600 25500.763750000002 7.083545486111111 3.8513860704446503
debate-of-three 25 131700 25731.10375 7.147528819444444 3.886174372323107
```

Change `batch` to 64 and the numbers fall a lot:

```
solo 6 27400 588.6353354870776 0.1635098154130771 1.0
three-parallel 19 85800 1975.1456883697813 0.548651580102717 3.355465717557389
manager-of-three 20 92600 2157.3952112326047 0.5992764475646124 3.6650793473813916
debate-of-three 25 131700 2387.7352112326043 0.6632597808979457 4.056391227782524
```

The order stays the same in this plan, but the gaps change: the debate costs 3.89 times the solo agent at batch 1 and 4.06 times at batch 64. That is because decode, the cheap part to share, shrinks, and the parts that do not share count for more.

Numbers are accepted within 1e-6 relative error. Print them in full.

### What the numbers are worth

Treat the results as a careful estimate under stated assumptions. The rates come from one model on particular cards and will differ elsewhere. They cover GPU energy only, not the processor, cooling or the network. They are not the energy of Claude or other hosted models. The team designs are our own simple assumptions. The ratios in `times` rest on fewer assumptions than the absolute joules, but they still depend on the shape you chose.

## How it is tested

The test gives your command several plans and compares each printed line with the correct one: names in order, whole counts, and the three decimal columns within a relative error of 1e-6. A missing batch size must give a nonzero exit code. The ranking must be cheapest first.

## Common mistakes

- Sorting dearest first.
- Counting `tokens` as prompt plus completion only once per conversation. It is the sum of `new + hit + C` over every call.
- Applying the batch scaling to the whole joules rather than to decode.
- Using the stage 3 rate `eP` instead of the cache rates.
- Dividing `times` by the wrong design instead of the cheapest.

## How real systems do it

Teams compare designs on energy and quality together, because a design that is cheap but often wrong can cost more per correct answer. The Anthropic write-up says multi-agent systems use about 15 times the tokens of chat and pay off only on high-value tasks. The paper also reports that a single-rate accounting rule can misprice energy by about 20 times under serial serving, and by about 1.4 times when decode is priced at batch 64 rates, so a single rate is not a safe shortcut.

## Explain it back

Your ranking says which design uses the least energy. What question does a ranking by energy alone leave unanswered? Write down one thing you would need to know before you chose a design from this list.
