## What you are building

Most backtests lie before a single trade is placed, because the input price data is messy. Missing fields, impossible dates, `NaN` values, inverted highs and lows, and duplicate rows silently poison returns and signals. In this stage you build a strict OHLCV bar cleaner that reads a raw CSV, drops every invalid row, resolves duplicate dates cleanly, and prints the valid bars in chronological order.

## The idea

### What a price bar means

Each row summarizes trading over one day with six fields: `date`, `open`, `high`, `low`, `close`, and `volume`.

- `open` is the first traded price of the day.
- `close` is the last traded price of the day.
- `high` is the highest traded price of the day, so it cannot be lower than `open`, `close`, or `low`.
- `low` is the lowest traded price of the day, so it cannot be higher than `open` or `close`. Note that `high >= low` alone does not give you this: you must check `open` and `close` against both bounds separately.
- `volume` is how many shares or units traded, so it must be a non-negative whole number (`0` is allowed for a quiet day).
- Prices must be strictly positive (`> 0`) and finite (no `NaN`, `inf`, or `-inf`).

### Validate before updating duplicates

Real data vendors often emit a preliminary row and later publish a corrected row for the same date. The rule here is: **for duplicate dates, the last valid row wins**.

Think about what happens when row 1 for `2024-01-05` is valid and row 2 for `2024-01-05` is corrupted (for example, `close` is `-10` or `volume` is `abc`). If you delete or overwrite the stored row before finishing every check on row 2, you lose good data. Validate all six fields into temporary variables first, and only write into `bars[date]` once every single check succeeds.

### Strict date checking

In Python 3.11 and later, `datetime.date.fromisoformat()` accepts compact formats like `20240105` and ISO week strings like `2024-W01-1`. This stage expects exact `YYYY-MM-DD` dates that also exist on the calendar, so check both the shape (`^\d{4}-\d{2}-\d{2}$`) and `datetime.date.fromisoformat(date_str)`. That accepts leap day `2024-02-29` while rejecting `2023-02-29`, `2024-13-01`, `2024-04-31`, and `20240105`.

### Sorting ISO dates

Because every valid date is formatted as `YYYY-MM-DD` with zero-padded month and day, sorting the date strings alphabetically puts them in exact chronological order.

## Your task

Implement the `bars` command:

```
python main.py bars IN
```

`IN` is a CSV file whose first line is the header `date,open,high,low,close,volume`. Drop any data row if any of the following is true:

- It has fewer or more than 6 fields (including blank lines).
- `date` is not a real calendar date formatted as `YYYY-MM-DD`.
- Any of `open`, `high`, `low`, `close` does not parse as a number or is not finite (`nan`, `inf`, `-inf`).
- Any price is less than or equal to `0`.
- `volume` is negative or not an integer (reject decimals such as `12.5` or `100.0`).
- `high < max(open, close, low)` or `low > min(open, close)`.

When the same date appears more than once, keep the **last valid** row. Print all surviving rows sorted by date, one per line, separated by single spaces, with every price formatted to 2 decimal places:

```
date open high low close volume
```

If no valid rows remain, print nothing and exit with code 0.

### Worked example

Given this input CSV:

```
date,open,high,low,close,volume
2024-03-04,50,52.5,49,51.25,800
2024-03-01,48,49,47.5,48.5,700
2024-03-01,48,47,47.5,47.5,700
2024-02-30,50,51,49,50,100
2024-03-01,48.2,49.5,47.8,49.1,650
2024-03-02,49,50,48,0,300
```

- Row 1 (`2024-03-04`) is valid.
- Row 2 (`2024-03-01`) is valid for now.
- Row 3 (`2024-03-01`) is dropped because `high` (47) is below `max(48, 47.5, 47.5)`. It does not erase row 2.
- Row 4 (`2024-02-30`) is dropped because February never has a 30th day, even in a leap year.
- Row 5 (`2024-03-01`) is valid and replaces row 2.
- Row 6 (`2024-03-02`) is dropped because `close` is `0`, and prices must be greater than `0`.

Output sorted by date:

```
2024-03-01 48.20 49.50 47.80 49.10 650
2024-03-04 50.00 52.50 49.00 51.25 800
```

## How it is tested

The test runs your program on a header-only CSV, an all-invalid CSV, a valid leap-day bar (`2024-02-29`), flat bars where all four prices are equal, zero-volume bars, duplicate dates (valid replacing valid, and invalid following valid), and targeted cases for every single drop rule: missing/extra columns, blank lines, bad dates (non-leap Feb 29, month 13, day 31 of April, compact `20240105`), `nan`, `inf`, `-inf`, non-numeric text, zero and negative prices, negative and fractional volumes (including `100.0`), and OHLC violations (`high < open`, `high < close`, `high < low`, `low > open`, `low > close`). It also runs a shuffled dataset of hundreds of randomly generated rows from a fixed seed and checks every line of output.

## Common mistakes

- Keeping the **first** valid row on duplicate dates (`if date not in rows:`) instead of overwriting with the **last** valid row.
- Deleting or overwriting an earlier valid row when a later row for the same date fails validation.
- Forgetting to sort the output by date, leaving rows in CSV input order.
- Checking only `high >= low` and forgetting that `open` and `close` must also lie between `low` and `high`.
- Checking `float()` without `math.isfinite()`, which lets `nan` and `inf` slip through (and note `nan <= 0` is `False` in Python).
- Using `float()` for `volume` instead of `int()`, which accidentally accepts values like `10.5` or `100.0`.
- Calling `date.fromisoformat()` without checking the `YYYY-MM-DD` format first.

## How real systems do it

Real data pipelines keep the raw vendor file untouched and write a cleaned copy next to it, so every result can be traced back to its input. They also count or log the rows they drop, because a sudden jump in dropped rows usually means the feed changed format. Vendors revise bars after the fact, so serious research systems store which version of a bar was known on each day. This stage only handles the simple case of one file with the latest values.

## Explain it back

In your own words: why does `nan <= 0` fail to catch `NaN` prices in Python, and why must you wait until all checks pass before updating the dictionary entry for a date? Why would a team keep the raw file next to the cleaned one?
