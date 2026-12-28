## What you are building

Testing your simulator only against hand-written expectations can miss a blind spot you built into both your code and your mental model. In this final stage you combine your order book from stage 6 (without a volume cap) with your commission and cash/equity ledger from stages 4 and 5 into a single `backtest` command, and the test checks your output directly against **backtrader**, an established Python backtesting library.

## The idea

### Differential testing against a real engine

When you compare your own code with an independent implementation on the same inputs, that technique is called **differential testing**. If both engines agree on every fill date, side, quantity, fill price, commission, ending cash, and ending equity across both hand-crafted edge cases and random sequences, you gain real confidence that you did not smuggle look-ahead bias, gap-pricing bugs, or sign errors into your engine.

### Putting stages 4, 5, and 6 together

The execution and accounting rules are the exact ones you already built, with two simplifications for an exact match with backtrader's default broker:

- **No volume cap:** every triggered order fills its full quantity on the bar where it triggers (there is no `PERCENT` argument and no partial fills).
- **No spread or slippage:** fill prices follow the exact stage 6 gap-aware rules for `market`, `limit`, and `stop` orders.

Commission is a percentage of the **executed fill value**, in basis points (`1 bp = 0.01% = 1 / 10000`):

```
commission = quantity * fill_price * COMMISSION / 10000
```

- On a **buy**: `position += quantity` and `cash -= quantity * fill_price + commission`.
- On a **sell**: `position -= quantity` and `cash += quantity * fill_price - commission`.

Always keep full floating-point precision internally and round only when printing. After the last bar, mark the remaining position to market at the last bar's `close`:

```
final_equity = final_cash + position * last_close
```

### Matching backtrader's execution order

An order decided at the close of date `d` is placed at the end of bar `d` and first becomes eligible on the **next** bar. Orders stay active until filled (good-til-canceled). If multiple orders trigger on the same bar, they execute in `(decision_date, file_line)` priority order. Orders decided on the last bar never fill.

## Your task

Implement the `backtest` command:

```
python main.py backtest BARS ORDERS CASH COMMISSION
```

- `BARS` is a clean stage 1 CSV (`date,open,high,low,close,volume`). Rows may be unsorted; sort them by `date` ascending.
- `ORDERS` uses the stage 6 format:
  - `date side quantity market`
  - `date side quantity limit PRICE`
  - `date side quantity stop PRICE`
  Orders may arrive in any order in the file.
- `CASH` is starting cash. Negative positions (shorts) and negative cash are allowed (no cash or margin limit).
- `COMMISSION` is a non-negative number in basis points of fill value (it may be fractional, such as `12.5`).

Print one line per fill, ordered by `fill_date` then priority `(decision_date, file_line)`, single spaces:

```
date side quantity price commission
```

Both `price` and `commission` are formatted to **2 decimal places** (`:.2f`). After all fill lines, print two summary lines (2 decimal places each):

```
final_cash X
final_equity X
```

If there are no fills, print only `final_cash` and `final_equity`.

### Worked example

`CASH = 100000.00`, `COMMISSION = 10` (`commission_rate = 10 / 10000 = 0.001`).

`BARS`:

```
date,open,high,low,close,volume
2024-01-02,100.00,103.00,99.00,101.00,1000
2024-01-03,95.00,99.00,94.00,98.00,1000
2024-01-04,104.00,106.00,102.00,103.00,1000
2024-01-05,100.00,102.00,96.00,99.00,1000
```

`ORDERS`:

```
2024-01-02 buy 50 market
2024-01-02 buy 100 limit 98.00
2024-01-02 sell 60 stop 97.00
2024-01-03 buy 40 stop 102.00
2024-01-05 sell 20 market
```

Step by step:

1. **`2024-01-02`** (`open = 100.00`): no active orders yet. After close, enqueue line 0 (`buy 50 market`), line 1 (`buy 100 limit 98.00`), and line 2 (`sell 60 stop 97.00`).
2. **`2024-01-03`** (`open = 95.00, high = 99.00, low = 94.00, close = 98.00`):
   - `buy 50 market`: fills at `95.00`. Commission `50 * 95.00 * 0.001 = 4.75`. `position = 50`, `cash = 100000.00 - 4750.00 - 4.75 = 95245.25`.
   - `buy 100 limit 98.00`: `open = 95.00 <= 98.00`, so it fills at `95.00` (gap improvement). Commission `100 * 95.00 * 0.001 = 9.50`. `position = 150`, `cash = 95245.25 - 9500.00 - 9.50 = 85735.75`.
   - `sell 60 stop 97.00`: `open = 95.00 <= 97.00`, so it fills at `95.00` (gap through stop). Commission `60 * 95.00 * 0.001 = 5.70`. `position = 90`, `cash = 85735.75 + 5700.00 - 5.70 = 91430.05`.
   - After close, enqueue `buy 40 stop 102.00`.
3. **`2024-01-04`** (`open = 104.00, high = 106.00, low = 102.00, close = 103.00`):
   - `buy 40 stop 102.00`: `open = 104.00 >= 102.00`, so it fills at `104.00` (gap through stop). Commission `40 * 104.00 * 0.001 = 4.16`. `position = 130`, `cash = 91430.05 - 4160.00 - 4.16 = 87265.89`.
4. **`2024-01-05`** (`open = 100.00, high = 102.00, low = 96.00, close = 99.00`): no active orders. `sell 20 market` is decided on the last bar, so it never fills.
5. **Final equity** (`last_close = 99.00`, `position = 130`):
   - `final_equity = 87265.89 + 130 * 99.00 = 87265.89 + 12870.00 = 100135.89`.

Sanity check: the 90 net shares bought at `95.00` gained `90 * (99.00 - 95.00) = +360.00`, the 40 shares bought at `104.00` lost `40 * (99.00 - 104.00) = -200.00`, and total commissions were `4.75 + 9.50 + 5.70 + 4.16 = 24.11`. Net P&L is `360.00 - 200.00 - 24.11 = +135.89`.

Output:

```
2024-01-03 buy 50 95.00 4.75
2024-01-03 buy 100 95.00 9.50
2024-01-03 sell 60 95.00 5.70
2024-01-04 buy 40 104.00 4.16
final_cash 87265.89
final_equity 100135.89
```

## How it is tested

The test downloads and verifies a pinned pure-Python `backtrader` wheel once, runs each scenario through both your `backtest` command and `backtrader` (configured with `Cerebro(stdstats=False)`, `broker.set_checksubmit(False)`, percentage commission `COMMISSION / 10000`, and a large starting cash of `1000000000` so nothing is rejected for margin), and compares every line.

Scenarios include the worked example, an empty `ORDERS` file, a single-bar `BARS` file, a full matrix of gap/exact-open/intraday/miss cases for limit and stop orders, zero and high commissions, unsorted bars with shuffled orders and long/short reversals, and a seeded random run of 80 bars and 90 shuffled orders at `12.5` bps commission. Dates, sides, and quantities must match exactly; prices, commissions, `final_cash`, and `final_equity` are accepted within `0.01`.

## Common mistakes

- Activating orders decided on date `d` before processing bar `d`, causing same-bar look-ahead fills.
- Computing commission from the order's target limit/stop price instead of the actual `fill_price` (which differs on gap fills).
- Adding `commission` to `cash` on sell orders instead of subtracting it.
- Keeping a volume cap from stage 6 when `backtest` has no volume cap.
- Formatting `price` to 4 decimal places (as in stage 5) instead of 2 decimal places.
- Dividing `COMMISSION` by `100` (percent) instead of `10000` (basis points).

## How real systems do it

Teams check a new engine by running the same strategy through a trusted engine and comparing the results trade by trade, which is called a differential test. It quickly catches sign errors, timing errors and rounding mistakes. Agreement does not prove the strategy is sound, because two engines can share the same wrong assumption about costs or fills. For that reason the comparison is usually run on simple orders first and then on the full strategy.

## Explain it back

In your own words: why is cross-checking against an independent engine like `backtrader` stronger than only testing against your own expected-value helper function?
