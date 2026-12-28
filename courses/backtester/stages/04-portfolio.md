## What you are building

Fills alone do not tell you whether a strategy made or lost money. To turn a stream of fills into a profit-and-loss series you can pass to `metrics`, you need a **portfolio ledger** that tracks how many shares you hold, how much cash you have, and what the whole account is worth at the close of every bar. In this stage you build that daily mark-to-market ledger.

## The idea

### Cash, positions, and mark-to-market equity

At the start of the backtest you hold `0` shares and `CASH` dollars. Each fill updates both numbers using the exact fill price (the next bar's `open`, from stage 3):

- **Buy** `quantity` shares at `price`: `position += quantity` and `cash -= quantity * price`.
- **Sell** `quantity` shares at `price`: `position -= quantity` and `cash += quantity * price`.

At the end of every bar, after applying all fills that happen on that bar, you **mark the position to market** using that bar's `close` price:

```
equity = cash + position * close
```

Think about why you value the position at `close` rather than `open`: each line in the output represents the state of your account at the **end** of that trading day, once the bar's fills have already executed at the open and the market has closed at `close`. Even if a bar has no fills, your equity still moves whenever `position != 0` and `close` changes.

### Short positions and negative balances

In this backtester there is no cash or margin limit, and **short positions** (negative `position`) are allowed. The same single formula handles both long and short positions automatically:

- When you sell shares you do not own, `position` becomes negative and `cash` increases by the sale proceeds.
- Multiplying that negative `position` by `close` **subtracts** the cost to buy those shares back at the closing price.
- If the stock drops after you short it, `position * close` shrinks in magnitude while `cash` stays high, so `equity` rises.
- If the stock spikes after you short it, `equity` falls and can even become negative.
- Likewise, buying more stock than your starting `CASH` simply pushes `cash` below zero (like borrowing on margin).

## Your task

Implement the `portfolio` command:

```
python main.py portfolio BARS ORDERS CASH
```

- `BARS` is a clean CSV in the stage 1 format (`date,open,high,low,close,volume`). Rows may be unsorted; sort them by `date` ascending.
- `ORDERS` has lines of the form `date side quantity`, filled as market orders at the next bar's `open` using the stage 3 rules (priority is `(decision date, file line)`, and orders on the last bar never fill).
- `CASH` is the starting cash amount (a finite number).

Print **one line per bar** in ascending date order, using single spaces:

```
date position cash equity
```

- `position` is an integer (may be negative, zero, or positive).
- `cash` and `equity` are printed with 2 decimal places (`:.2f`). Keep full floating-point precision internally and round only when printing.
- If `ORDERS` is empty (or every order falls on the last bar), every bar still prints with `position` equal to `0` and both `cash` and `equity` equal to `CASH`.

### Worked example

`CASH = 10000.00`

`BARS`:

```
date,open,high,low,close,volume
2024-01-02,100.00,104.00,99.00,102.00,1000
2024-01-03,104.00,106.00,101.00,105.00,1200
2024-01-04,106.00,108.00,100.00,101.00,900
2024-01-05,100.00,103.00,98.00,99.00,800
```

`ORDERS`:

```
2024-01-02 buy 10
2024-01-03 sell 15
2024-01-05 buy 5
```

Step by step:

1. **`2024-01-02`** (open `100.00`, close `102.00`): no fills yet (`buy 10` waits for the next bar). `position = 0`, `cash = 10000.00`, `equity = 10000.00 + 0 * 102.00 = 10000.00`.
2. **`2024-01-03`** (open `104.00`, close `105.00`): fill `buy 10` at `104.00`. `position = 10`, `cash = 10000.00 - 10 * 104.00 = 8960.00`, `equity = 8960.00 + 10 * 105.00 = 10010.00`.
3. **`2024-01-04`** (open `106.00`, close `101.00`): fill `sell 15` at `106.00`. `position = 10 - 15 = -5` (short 5 shares), `cash = 8960.00 + 15 * 106.00 = 10550.00`, `equity = 10550.00 + (-5) * 101.00 = 10045.00`.
4. **`2024-01-05`** (open `100.00`, close `99.00`): `buy 5` is on the last bar, so it never fills. `position = -5`, `cash = 10550.00`, `equity = 10550.00 + (-5) * 99.00 = 10055.00`.

Sanity check: the long 10 shares gained `10 * (106.00 - 104.00) = +20.00`, and the short 5 shares gained `5 * (106.00 - 99.00) = +35.00`. Total profit is `+55.00`, matching `10055.00 - 10000.00`.

Output:

```
2024-01-02 0 10000.00 10000.00
2024-01-03 10 8960.00 10010.00
2024-01-04 -5 10550.00 10045.00
2024-01-05 -5 10550.00 10055.00
```

## How it is tested

The test runs your program on the worked example, an empty `ORDERS` file, a single-bar `BARS` file with orders, a case with negative cash and negative equity (no margin limit), unsorted `BARS` rows with weekend/holiday gaps and same-date order ties, and a seeded random dataset of 80 bars and 100 shuffled orders. Dates and positions must match exactly; `cash` and `equity` are accepted within an absolute error of `0.01`.

## Common mistakes

- Marking equity at the bar's `open` instead of its `close`.
- Recording `equity` **before** applying the current bar's fills instead of after.
- Using `abs(position) * close` in the equity formula, which turns a short liability into a positive asset.
- Printing one line per fill instead of one line per bar (skipping bars that have no fills).
- Blocking buys when `cash` drops below zero or blocking sells when `position` drops below zero.
- Formatting `-0.00` or printing `position` as a float (`10.0`) instead of an integer (`10`).

## How real systems do it

Brokers and backtest engines keep position, cash and equity as running totals and recompute equity at each close, which is called marking to market. Desks reconcile these totals against the broker's statement, because that is how fill and cash bugs get caught. Many systems also track the average cost of the position so that realised and unrealised profit are reported separately, which this stage does not need. The trade-off is simplicity against the extra bookkeeping that tax reporting and risk systems require.

## Explain it back

In your own words: when you sell 15 shares while holding 10 at a price of 106.00, why does cash jump by 1590.00 while equity only changes by the gain on the shares relative to their mark?
