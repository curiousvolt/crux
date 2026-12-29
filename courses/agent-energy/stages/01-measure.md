## What you are building

Over this course you will build a calculator. You give it a description of an AI agent design, and it tells you roughly how much energy the design will use, before you run it. It can also compare designs and rank them.

A calculator needs numbers to start from, and the numbers must be real. So we begin with the smallest honest measurement: how much energy did one call to an AI model use? In this stage your program turns raw readings from a graphics card (a GPU) into joules.

## The idea

### Words you need

A **model call** is one request to an AI model: you send text, you get text back. The text is cut into small pieces called **tokens**, usually a short word or part of a word. This course counts tokens, not words.

A **joule** (J) is a small amount of energy. Lifting an apple one metre uses about one joule. A **watt** (W) is a rate: one joule every second. A 24 W device uses 24 joules each second it runs. A **watt-hour** (Wh) is one watt for one hour, which is 3600 joules. A 10 W light bulb left on for an hour uses 10 Wh.

### The counter

A GPU keeps a running total of the energy it has used, like the electricity meter in a house. NVIDIA cards offer this total through a library called NVML. The counter counts in **millijoules** (mJ), thousandths of a joule. It counts from the last time the driver was loaded, and it only goes back to zero when the driver is reloaded. To measure a call you read the meter before, read it after, and subtract.

### Idle power

A GPU that is doing nothing still draws power, as a car engine burns fuel at a red light. This is the **idle power**. A call that takes 10 seconds on a card that idles at 24 W would show 240 J on the meter even if the card did no work. We want the energy caused by the call, so we remove the idle part. The idle part is the idle power times the seconds the call took.

Small errors in the readings can make the result slightly negative. A call cannot give energy back, so the rule is: never report less than 0. This floor is a choice. It hides the error in the reading, and when you average many short calls the result comes out a little high.

### Where the data comes from

The measurements in this course follow a method used in a 2026 research paper. Your program does not touch a GPU. It reads a text file that holds the numbers someone already collected. A real GPU reading would work the same way.

## Your task

Add the command

```
python main.py measure IN
```

`IN` is a text file with one call per line and four numbers on each line, separated by spaces:

```
before_mJ after_mJ seconds idle_watts
```

For each line print one number: the joules used above idle. Work out for yourself how to get joules from the counter values and how to subtract the idle part.

Example. If the file holds

```
1000000 1250000 10 24
2000000 2400000 8 24
5000 5800 2 24
```

the program prints

```
10.0
208.0
0.0
```

The third line shows the floor: the meter rose by only 0.8 J, idle would explain 48 J, so the answer is 0, not a negative number.

Rules:

- The numbers can have decimals, so read them as decimals.
- Skip blank lines. The file may end with one. This holds for every text file in this course.
- An empty file prints nothing.
- Print numbers in full, as `print(x)` does. Do not round. `0` and `0.0` are both fine.
- Exit with code 0.

### How to build it, and the data folder

Write the arithmetic as a **function** that takes the four numbers and returns the joules, and keep file reading and printing in a thin layer around it. Later stages reuse your earlier pieces, so every stage from now on should be a function you can call, not a block of code that only runs from the command line. A good habit is one file per topic. The starter's `main.py` already has a `measure` function waiting and a place to add commands.

Your starter has a folder `data` with sample files for later stages: `coeffs.json` (stages 3, 4 and 6), `shape.json` (stages 7, 8 and 10), `rates.json` (stages 8, 10 and 11), `batch.txt` (stages 10 and 11), `service.json` (stage 10), `plan.json` (stage 11) and `results.txt` (stages 12 and 13). Do not edit them. The tests bring their own files, and these are there so you can try your commands on real-looking input.

## How it is tested

The test runs your command on several small files and compares each printed number with the correct one. A number counts as right if it is within one part in a million of the correct value, or within 0.000000001 when the correct value is close to zero. The cases include the floor at zero, decimal numbers, a blank last line and an empty file.

## Common mistakes

- Forgetting that the counter is in millijoules while idle power is in watts. Mixed units give answers that are off by a factor of 1000.
- Subtracting idle power but not multiplying it by the seconds.
- Printing negative numbers instead of 0.
- Crashing on a blank last line.
- Converting to whole numbers and losing the decimals.
- Rounding before printing.

## How real systems do it

A counter is read at a point in time, so the answer depends on when each reading is taken. The measurement paper this course uses windows its readings and floors negative values, and it says both choices are its own. Every energy number is only as good as those choices, so a careful team writes the window and the floor rule down next to the number.

## Explain it back

Why must we subtract the idle part, and what would go wrong if we compared a short call with a long call without doing so? Why does the floor at 0 make the average of many short calls too high?
