## What you are building

You have rates, either from the paper or from your own fit. How good are they? A law that is off by 2 percent can guide a decision. One that is off by 60 percent cannot. In this stage your program takes a set of rates and a set of measured tasks, and reports two numbers that say how far the predictions are from the truth.

## The idea

### Predicted and measured

For each record `P C K E`, the **prediction** is `eP*P + eC*C + eKV*K`, and E is the **measured** energy. The two will never match exactly. We summarise the gaps in two ways.

### Median error

For each record, the error as a percentage is

```
abs(predicted - E) / E * 100
```

Ignore the sign: a miss of 5 below and a miss of 5 above are equal. Dividing by E makes it a share of the true value, so a 10 J miss on a 100 J task counts more than on a 10,000 J task.

The **median** is the middle value after sorting. With five errors it is the third. With an even number, such as four, it is the mean of the two middle values (the second and the third). The median is a good summary because a few wild records do not move it. The mean would be pulled by them.

### r2

The second number, called **r2** (or R squared), asks: how much better is my law than the dullest guess, which is to predict the average energy for every task? It is

```
1 - sum((E - predicted)^2) / sum((E - mean E)^2)
```

The top sum is how far the predictions miss, squared and added. The bottom sum is how spread out the measured values are around their own mean. If the predictions are perfect the top is 0, so r2 is 1. If the law is no better than the average, r2 is near 0. It can even go below 0 if the law is worse than the average. A value near 1 is good. The paper reports about 0.96 for its law on real data.

### A worked example

Rates `eP = 0.016`, `eC = 5.375`, `eKV = 1.7e-5` and four records:

```
1000 100 105000 600
2000 200 420000 1100
500 400 280000 2200
4000 50 201250 330
```

The predictions are 555.285, 1114.14, 2162.76 and 336.17125. The errors in percent are 7.4525, 1.2855, 1.6927 and 1.8701. Sorted: 1.2855, 1.6927, 1.8701, 7.4525. The count is even, so the median is the mean of 1.6927 and 1.8701, about 1.7814.

For r2: the mean of the four E values is 1057.5. The sum of squared misses is about 3624.27. The sum of squared distances from the mean is 2045675. So r2 = 1 - 3624.27 / 2045675, about 0.99823.

## Your task

Add the command

```
python main.py score COEFFS RECORDS
```

`COEFFS` is the JSON file of stage 3. `RECORDS` is the file of stage 5 with lines `P C K E`, where E is above 0. Print two lines:

```
median_error N
r2 N
```

For the example above, with `data/coeffs.json` as the rates, the program prints `median_error 1.7814015151515081` and `r2 0.9982283242687316`.

Print numbers in full. They are accepted within one part in a million (1e-9 absolute near zero). The percentage is a number from 0 up, not a fraction: print 1.78, not 0.0178.

If every E is the same, the bottom sum of r2 is 0 and the formula breaks. The test does not use such a file, so you do not need to handle it.

Write the prediction as a function and reuse your stage 5 reader for the records.

## How it is tested

The test runs your command on several rate and record files and compares both lines with the correct values, within 1e-6 relative error. Expect both odd and even numbers of records.

## Common mistakes

- Taking the median of the wrong thing, for example of the signed errors. The sign is dropped first.
- For an even count, taking the lower middle value instead of the mean of the two.
- Dividing by the predicted value instead of the measured one.
- Printing a fraction instead of a percentage.
- Mean of the errors instead of the median.
- Using the sum of E instead of the mean of E in the bottom of r2.

## How real systems do it

A fit scored only on the records it was fitted to always looks better than it is, so careful teams keep some tasks aside and score the law on them. Median error and r2 answer different questions: the median says how far a typical prediction misses, while r2 compares the law with the simplest guess, the average energy. A law can have a small median error and still miss badly on a few tasks, so good reports show both numbers.

## Explain it back

A law has a median error of 2 percent but an r2 of 0.5. How can both be true? What does each number tell you that the other does not? Why should a score be checked on tasks that the rates were not fitted to?
