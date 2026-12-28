## What you are building

The single easiest way to make a fake fortune in a backtest is **look-ahead bias**: deciding to trade using a bar's closing price and then pretending you bought at that very same closing price (or worse, at an earlier price from that day). In reality, you only know a bar's close once the trading day is over, so the earliest honest fill is the **open of the next bar**. In this stage you build the order execution loop that enforces that rule.

## The idea

### Decision time vs. fill time

Imagine you check the market at 4:00 PM on Tuesday when the bar closes, see a signal, and submit a buy order. Tuesday is over. Your order cannot travel back in time to fill at Tuesday's close or Tuesday's open. It waits until the next available trading bar, Wednesday morning, and fills at that bar's **open** price.

What if Tuesday is actually Friday? Then there are no bars on Saturday or Sunday. You must not add one calendar day blindly (`date + timedelta(days=1)`). You move forward **one row in the sorted bars table**, which lands on Monday (or Tuesday after a holiday).

What if the order is decided on the **last bar** in `BARS`? There is no next bar yet, so the order never fills and produces no output line.

### Preserving file order on ties

The `ORDERS` file can arrive in any chronological order, and several orders can share the same decision date (for example, a strategy emitting both a `sell` and a `buy` on the same close). All orders from the same bar fill on the next bar at the same open price.

When sorting fills for output, sort by:

1. `fill_date` (ascending), then
2. the order's original line position in `ORDERS` (ascending).

If you accidentally call `fills.sort()` on tuples like `(fill_date, side, quantity, price)`, Python breaks ties alphabetically on `side`, quietly putting `buy` before `sell` even when `sell` appeared earlier in `ORDERS`. Include the original line index as the second sort key (or rely on sorting by `(fill_date, order_index)` directly) so ties stay in exact `ORDERS` file order.

## Your task

Implement the `run` command:

```
python main.py run BARS ORDERS
```

- `BARS` is a clean CSV in the stage 1 format (`date,open,high,low,close,volume`), with unique real dates.
- `ORDERS` is a text file with one order per line in the form `date side quantity`:
  - `date` is always present in `BARS`.
  - `side` is `buy` or `sell`.
  - `quantity` is a positive integer.
  - Lines may appear in any order (dates may be unsorted and repeated).

For each order:

- Find the bar matching `date`.
- If it is the last bar in `BARS`, drop it (it never fills).
- Otherwise, fill it on the **next** bar at that next bar's `open` price.

Print one line per fill, sorted by `fill_date` with ties in `ORDERS` file order, single spaces, and price formatted to 2 decimal places:

```
fill_date side quantity price
```

If there are no fills (for example, `ORDERS` is empty or every order is on the last bar), print nothing and exit with code 0.

### Worked example

`BARS`:

```
date,open,high,low,close,volume
2024-01-05,100.00,103.00,99.00,102.00,1000
2024-01-08,103.50,106.00,102.00,105.00,1200
2024-01-09,104.00,107.00,103.00,106.00,900
```

`ORDERS`:

```
2024-01-08 buy 10
2024-01-05 sell 5
2024-01-09 buy 20
2024-01-05 buy 15
```

- `2024-01-08 buy 10` (index 0) fills on the next bar `2024-01-09` at its open `104.00`.
- `2024-01-05 sell 5` (index 1) fills on the next bar `2024-01-08` (skipping the weekend) at its open `103.50`.
- `2024-01-09 buy 20` (index 2) is on the last bar, so it never fills.
- `2024-01-05 buy 15` (index 3) fills on `2024-01-08` at `103.50`.

Sorted by `(fill_date, order_index)`:

```
2024-01-08 sell 5 103.50
2024-01-08 buy 15 103.50
2024-01-09 buy 10 104.00
```

Notice `sell 5` comes before `buy 15` because line 1 preceded line 3 in `ORDERS`.

## How it is tested

The test runs your program on the worked example (including a weekend gap and a last-bar order), an empty `ORDERS` file, a single-bar `BARS` file with orders, orders placed on the first bar and second-to-last bar, multiple orders on the last bar, out-of-order dates with same-date ties where `sell` precedes `buy` and larger quantities precede smaller ones, and a randomized dataset of bars with multi-day gaps and shuffled orders from a fixed seed. Every bar uses distinct open and close prices so filling at the wrong bar or wrong price column is caught immediately.

## Common mistakes

- Filling at the **same** bar's close instead of the next bar's open (look-ahead bias).
- Filling at the next bar's **close** instead of the next bar's **open**.
- Adding 1 calendar day (`timedelta(days=1)`) instead of advancing to the next bar in `BARS`, which breaks on weekends and holidays.
- Sorting fills with bare `.sort()` on `(fill_date, side, quantity, price)`, which breaks tie order whenever `sell` appears before `buy`.
- Netting or deduplicating multiple orders placed on the same date instead of emitting one fill per order.
- Crashing with `IndexError` when an order sits on the last bar instead of skipping it.

## How real systems do it

Event-driven engines such as backtrader handle one bar at a time and only let an order fill on a later bar, which is the rule this stage uses. Vectorised research code, which works on whole columns at once, is faster to write but makes it easy to trade on the same close that generated the signal. Professional systems add queue position, partial fills and latency models, which a daily bar cannot show, so filling at the next open is already a simplification. The trade-off is research speed against timing realism, and filling on a later bar is the cheapest way to rule out look-ahead.

## Explain it back

In your own words: why does filling an order at the same bar's close create look-ahead bias, and how does skipping the last bar's orders keep the simulation honest?
