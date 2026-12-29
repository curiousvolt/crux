## What you are building

A strategy that looks brilliant with free, frictionless fills often loses money once you pay to cross the spread, absorb execution slippage, and pay broker commissions. In this stage you add realistic **trading costs** to the market-order loop from stage 3 and report every fill along with the ending cash and equity.

## The idea

### Basis points

Trading costs are usually quoted in **basis points (bps)**. One basis point is one hundredth of a percent:

```
1 bp = 0.01% = 1 / 10000 = 0.0001
```

Using basis points keeps small percentages readable (for example, `4 bps` instead of `0.0004`) and makes the cost independent of a stock's share price.

### Spread and slippage move against you

A quoted **bid-ask spread** is the full gap between the ask (buy price) and the bid (sell price). Relative to the midpoint (`open`), a buyer pays **half** the spread and a seller gives up **half** the spread. **Slippage** is extra adverse price movement beyond the spread when your order fills.

Combining both gives one adverse fraction:

```
impact = (SPREAD / 2 + SLIPPAGE) / 10000
```

- For a **buy**: `fill_price = open * (1 + impact)` (you pay **more** than `open`).
- For a **sell**: `fill_price = open * (1 - impact)` (you receive **less** than `open`).

### Commission is paid on fill value, always

Commission is a percentage of the **actual executed notional** (`quantity * fill_price`), not the raw `open`:

```
commission = quantity * fill_price * COMMISSION / 10000
```

Commission always leaves your account whether you buy or sell:

- On a **buy**: `position += quantity` and `cash -= quantity * fill_price + commission`.
- On a **sell**: `position -= quantity` and `cash += quantity * fill_price - commission`.

Keep full floating-point precision for `fill_price`, `commission`, `cash`, and `equity` throughout the simulation. Rounding each commission to cents before subtracting it introduces drift across hundreds of trades. Round **only when printing**.

## Your task

Implement the `costs` command:

```
python main.py costs BARS ORDERS CASH COMMISSION SPREAD SLIPPAGE
```

- `BARS` is a clean stage 1 CSV, sorted by `date` ascending.
- `ORDERS` has lines `date side quantity`, filled at the next bar's `open` using stage 3 priority rules `(decision date, file line)`. Orders on the last bar never fill.
- `CASH` is starting cash. Negative positions and negative cash are allowed (no cash or margin limit).
- `COMMISSION`, `SPREAD`, and `SLIPPAGE` are non-negative numbers in basis points (they may be fractional, such as `2.5`).

Print one line per fill in fill order:

```
date side quantity price commission
```

- `price` is formatted to **4 decimal places** (`:.4f`).
- `commission` is formatted to **2 decimal places** (`:.2f`).

After all fill lines, print two summary lines (2 decimal places each):

```
final_cash X
final_equity X
```

where `final_equity = final_cash + position * last_close` and `last_close` is the `close` of the last bar in `BARS`. If there are no fills, print only the two summary lines.

### Worked example

`CASH = 10000.00`, `COMMISSION = 10`, `SPREAD = 4`, `SLIPPAGE = 3`:

- `impact = (4 / 2 + 3) / 10000 = 5 / 10000 = 0.0005`
- `commission_rate = 10 / 10000 = 0.001`

`BARS`:

```
date,open,high,low,close,volume
2024-01-02,100.00,103.00,99.00,101.00,1000
2024-01-03,100.00,104.00,98.00,102.00,1000
2024-01-04,110.00,112.00,108.00,109.00,1000
```

`ORDERS`:

```
2024-01-02 buy 20
2024-01-03 sell 10
```

Step by step:

1. **Fill 1** (`2024-01-03`, `buy 20`, bar open `100.00`):
   - `fill_price = 100.00 * (1 + 0.0005) = 100.05` (prints `100.0500`)
   - `commission = 20 * 100.05 * 0.001 = 2.001` (prints `2.00`, kept as `2.001`)
   - `position = 20`
   - `cash = 10000.00 - 20 * 100.05 - 2.001 = 7996.999`
2. **Fill 2** (`2024-01-04`, `sell 10`, bar open `110.00`):
   - `fill_price = 110.00 * (1 - 0.0005) = 109.945` (prints `109.9450`)
   - `commission = 10 * 109.945 * 0.001 = 1.09945` (prints `1.10`, kept as `1.09945`)
   - `position = 10`
   - `cash = 7996.999 + 10 * 109.945 - 1.09945 = 9095.34955` (prints `9095.35`)
3. **Final equity** (last bar close `109.00`):
   - `final_equity = 9095.34955 + 10 * 109.00 = 10185.34955` (prints `10185.35`)

Output:

```
2024-01-03 buy 20 100.0500 2.00
2024-01-04 sell 10 109.9450 1.10
final_cash 9095.35
final_equity 10185.35
```

Sanity check: gross profit without costs is `10 * (110 - 100) + 10 * (109 - 100) = 190.00`. Subtract buy impact (`20 * 0.05 = 1.00`), sell impact (`10 * 0.055 = 0.55`), and total commission (`2.001 + 1.09945 = 3.10045`) to get `185.34955`.

## How it is tested

The test checks the worked example, an empty `ORDERS` file, zero costs, each cost parameter isolated on its own (commission only, spread only, slippage only), a high-cost large-trade case, fractional basis points with weekend gaps and same-date sell-before-buy ties, and a seeded random run of 60 bars and 80 shuffled orders. Dates, sides, and quantities must match exactly; prices, commissions, `final_cash`, and `final_equity` are accepted within `0.01`.

## Common mistakes

- Applying the **full** `SPREAD` on each side instead of `SPREAD / 2`, which doubles the spread cost on every round trip.
- Multiplying by `(1 + impact)` on sells too, which gives sellers a **better** price instead of a worse one.
- Computing commission from the raw `open` instead of the adjusted `fill_price`.
- Adding `commission` to `cash` on sells instead of subtracting it.
- Rounding `fill_price` to 4 decimals or `commission` to 2 decimals before updating `cash`.
- Dividing basis points by `100` (percent) instead of `10000` (basis points).

## How real systems do it

Trading cost is often split into the quoted bid-ask spread (the gap between the lowest ask and the highest bid, per the Wikipedia bid-ask spread article), slippage (the price moving while the order works) and commission or fees. Market impact grows with order size. The backtester zipline models it: by default an order may take at most 2.5 percent of a bar's volume, and the price moves against it by 0.1 times the square of that share ([slippage.py](https://github.com/quantopian/zipline/blob/master/zipline/finance/slippage.py), `VolumeShareSlippage`). Fixed basis points, as in this stage, leave order size out. The assumption matters most for a strategy that trades often, because it pays the cost many times. Execution teams compare their own fills with these assumptions and update them over time.

## Explain it back

In your own words: why does a buy order divide the bid-ask spread by two, and why would multiplying by `1 + impact` on a sell order make a backtest lie?
