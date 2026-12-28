## What you are building

So far the three rates came from a file. Where do they come from? From measurements. In this stage your program reads measured tasks and works out `eP`, `eC` and `eKV` itself, with no library. This is the hardest stage so far, and it has two jobs: decide what "best rates" means, and solve three equations in three unknowns by hand.

## The idea

### Records

A record is one measured task, on one line: `P C K E`. P and C are the totals of prompt and completion tokens, K is the reads built call by call as in stage 4, and E is the energy measured in joules. We want three rates so that `eP*P + eC*C + eKV*K` lands as near as possible to E on every record at once.

With more than three records no rates fit all of them exactly, because measurements are noisy. So we need a rule for "as near as possible".

### Least squares

For a guess of the rates, the **error** on a record is the measured E minus the guessed energy. Square each error (so that over and under count alike, and big misses count much more than small ones) and add them up. The **least squares** rates are the ones that make this sum smallest.

We use **no constant term**. Zero tokens must cost zero energy, so the guess is only the three rate terms and nothing added on.

Finding the smallest sum leads to exactly three equations, one for each rate, in the three unknown rates. They are called the **normal equations**. Working out what they look like is your job for this stage. Think of it this way: at the best rates, nudging one rate a tiny bit up or down does not change the squared-error sum to first order. That gives one condition per rate.

Start with a smaller case that has only one rate. Say energy is `rate * x`, and three records (x, E) are (1, 2.1), (2, 3.9) and (3, 6.2). The condition turns into a simple recipe: multiply each record by its own x, then add up all the records.

- Left side: `rate * (1*1 + 2*2 + 3*3)`, which is `rate * 14`.
- Right side: `1*2.1 + 2*3.9 + 3*6.2`, which is 28.5.

So the rate is 28.5 / 14, about 2.036. Try 2.0 and 2.1 and check that both give a larger sum of squared errors.

With three rates the same idea gives three equations. Ask what the condition says when you use the P column, then the C column, then the K column. Which pair of columns goes into each entry of the table, and which column goes with the right-hand side? Once you know, you have a table of 3 rows with 4 numbers each. The reading list has pages on least squares and on normal equations if you want to see why the idea works.

### Solving three equations

Here is a small system to work by hand:

```
2x +  y +  z =  7
4x + 3y + 5z = 25
2x + 5y + 2z = 18
```

Work it by hand, one step at a time. What can equation 1 let you remove from the other two?

1. Use equation 1 to remove x from equations 2 and 3. What do you get when you subtract the right multiples of equation 1? (The answer is `y + 3z = 11` and `4y + z = 11`.)
2. Use the new equation 2 to remove y from equation 3. Which multiple of `y + 3z = 11` removes y, and what is left for z?
3. Go back up. Use z to find y, then use y and z in equation 1 to find x.

Check your answers in the original three equations. You should get x = 1, y = 2 and z = 3.

One detail. If the number you divide by at some step is zero, swap that row with a lower one. It is safest to swap in the row with the largest number, because dividing by a tiny number magnifies rounding errors. Write this as a function that takes a table of 3 rows and 4 columns (three factors and a right-hand side) and returns the three answers.

### Bringing the columns to a similar size

K can be a billion while C is a few thousand. In the table you build, entries come from multiplying columns together, so some entries are around 10^18 and others around 10^6. A computer stores a number with about 16 significant digits, so when a huge number and a small one are mixed in one subtraction, the small one can vanish. Try `1e16 + 1 == 1e16` in Python: it prints `True`.

One way to fix this is to scale each column of the records before you build the table, so that every value is between 0 and 1. What does that scaling do to the answers, and how would you turn them back into rates for the original columns? A hint for the check: if you divided K by 1000 and you find a rate, that rate is for a unit of K that is 1000 times larger, so it comes out 1000 times bigger than the real rate.

On our test sizes a solver that swaps rows may survive without this step. It is cheap insurance, and a good habit for any least-squares code.

## Your task

Add the command

```
python main.py fit RECORDS
```

`RECORDS` has lines `P C K E`, numbers that may have decimals, at least 3 records, and the problem is always solvable. Print three lines:

```
eP N
eC N
eKV N
```

Use plain Python, no numpy or solver library.

Example. These four records were made from the rates 0.016, 5.375 and 1.7e-5 with no noise:

```
1000 100 105000 555.285
2000 200 420000 1114.14
500 400 280000 2162.76
4000 50 201250 336.17125
```

The answer is those rates, with tiny rounding differences such as `0.016000000000000205`.

Ask yourself, in order: how will you read the records? Which numbers do you divide by before you build the table, and how big is the table? After solving, how do you get back to the real rates? Then print the three rates.

## How it is tested

The test gives your command record files of the kind described above, with noise, and compares each rate with the exact least-squares answer. A rate is accepted within 1e-4 relative error, which is looser than in other stages because rounding in the solving step cannot be avoided when the rates differ so much in size. K is far larger than C in real records.

## Common mistakes

- Adding a constant term. This law has none.
- Building the table from sums of columns rather than sums of products of columns.
- Forgetting to undo the shrinking, or undoing it the wrong way round.
- Dividing by a zero pivot without swapping rows.

## How real systems do it

Real libraries solve least-squares problems from a factorisation of the data matrix, such as NumPy's lstsq, rather than by forming the normal equations. Forming the normal equations squares the condition number, so small numbers that still matter can be lost. The scaling and row swapping in this stage are the cheap version of the same care. A team that needs numbers it can trust would use a library solver and check it against a case with a known answer.

## Explain it back

Why does squaring the errors make big misses count more? Why would a fit with a constant term, which could soak up a fixed energy cost, not suit a law whose terms count tokens?
