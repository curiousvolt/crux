## What you are building

Not every order buys or sells immediately at the next open. Strategies also place **limit orders** (only fill at this price or better) and **stop orders** (trigger only after the market reaches this price). On top of that, real bars do not have infinite liquidity: you cannot fill 10,000 shares in a bar that only traded 500. In this stage you build an order book simulator with `market`, `limit`, and `stop` orders plus a per-bar **volume cap** and partial fills.

## The idea

### Order lifetime and priority

Just like before, an order decided on date `d` is placed at the **close** of bar `d` and first becomes eligible on the **next** bar. Unlike pure market orders, orders now **stay active until filled** (they are good-til-canceled).

Orders can arrive in any order in `ORDERS`. Priority between active orders is strictly:

1. `decision_date` (ascending), then
2. original file line index in `ORDERS` (ascending).

If an order decided on Monday (from line 5 of `ORDERS`) is still waiting on Wednesday, it has higher priority than an order decided on Tuesday (from line 1 of `ORDERS`). Because active orders keep their original priority even after a partial fill, storing newly eligible orders at the end of your active list at the **close** of each bar keeps the active list sorted automatically.

### Trigger rules and gap fills

On each bar `(open, high, low, close, volume)`, check each active order in priority order:

| Order | Side | If `open` already qualifies | Else if intraday range reaches target |
| --- | --- | --- | --- |
| `market` | `buy` or `sell` | `open` | (always triggers at `open`) |
| `limit` | `buy` | `open <= L` fills at **`open`** | `low <= L` fills at **`L`** |
| `limit` | `sell` | `open >= L` fills at **`open`** | `high >= L` fills at **`L`** |
| `stop` | `buy` | `open >= S` fills at **`open`** | `high >= S` fills at **`S`** |
| `stop` | `sell` | `open <= S` fills at **`open`** | `low <= S` fills at **`S`** |

Always check the `open` condition **first**. When a market gaps past your **limit** price, you get the better opening price (price improvement). When it gaps past your **stop** price, you get the worse opening price (gap slippage).

If neither condition holds, the order does not trigger on this bar, consumes zero volume, and stays active for the next bar. A higher-priority order that does **not** trigger never blocks a lower-priority order that does.

### Volume cap and partial fills

On each bar, the **total** quantity filled across **all** orders combined cannot exceed:

```
cap = (volume * PERCENT) // 100
```

Use integer arithmetic (`//`), not floating point! In Python's binary floating point, `int(100 * (29 / 100))` evaluates to `28` instead of `29`, because the closest binary number to 29/100 is slightly smaller than 29/100. Multiplying the integers first (`(volume * PERCENT) // 100`) gives the exact floor every time.

When an eligible order triggers on a bar:

- If `remaining_cap == 0`, skip it (never print a zero-quantity fill) and keep it active unchanged.
- Otherwise fill `fill_qty = min(order.remaining, remaining_cap)`, subtract `fill_qty` from both `remaining_cap` and `order.remaining`, and record the fill.
- If `order.remaining > 0`, the order stays active with its original type and target price. **A partly filled limit or stop order must meet its price condition again on a later bar before the rest fills.** It does not convert into a market order.

## Your task

Implement the `orders` command:

```
python main.py orders BARS ORDERS PERCENT
```

- `BARS` is a clean stage 1 CSV, sorted by `date` ascending.
- `ORDERS` has lines in one of three forms:
  - `date side quantity market`
  - `date side quantity limit PRICE`
  - `date side quantity stop PRICE`
- `PERCENT` is an integer from `1` to `100`.

Print one line per fill, ordered by `fill_date` then priority `(decision_date, file_line)`, single spaces, price formatted to 2 decimal places:

```
date side quantity price
```

Never print a zero-quantity fill. If no orders fill, print nothing and exit with code 0.

### Worked example

`PERCENT = 50` (each bar can fill at most `floor(volume * 50 / 100)` shares).

`BARS`:

```
date,open,high,low,close,volume
2024-01-02,100.00,102.00,99.00,101.00,100
2024-01-03,95.00,98.00,94.00,97.00,20
2024-01-04,102.00,104.00,100.00,103.00,40
2024-01-05,99.00,101.00,96.00,97.00,40
```

`ORDERS`:

```
2024-01-02 buy 6 market
2024-01-02 buy 10 limit 98.00
2024-01-02 sell 5 stop 97.50
```

Step by step:

1. **`2024-01-02`** (cap `50`): no active orders yet. After close, all three orders enter the active list in priority order: line 0 (`buy 6 market`), line 1 (`buy 10 limit 98.00`), line 2 (`sell 5 stop 97.50`).
2. **`2024-01-03`** (open `95.00`, high `98.00`, low `94.00`, volume `20`, cap `10`):
   - Line 0 (`buy 6 market`): fills `6` at `95.00`. Remaining cap `4`. Order complete.
   - Line 1 (`buy 10 limit 98.00`): `open = 95.00 <= 98.00`, so it triggers at **`95.00`** (gap improvement). Only `4` shares remain in the cap, so it fills `4` at `95.00`. Remaining cap `0`. Stays active with `6` shares left.
   - Line 2 (`sell 5 stop 97.50`): `open = 95.00 <= 97.50`, so it would trigger, but `remaining_cap` is `0`. Print nothing; it stays active with `5` shares left.
3. **`2024-01-04`** (open `102.00`, high `104.00`, low `100.00`, volume `40`, cap `20`):
   - Line 1 (`buy 6 limit 98.00`): `open = 102.00 > 98.00` and `low = 100.00 > 98.00`, misses! Stays active.
   - Line 2 (`sell 5 stop 97.50`): `open = 102.00 > 97.50` and `low = 100.00 > 97.50`, misses! Stays active.
4. **`2024-01-05`** (open `99.00`, high `101.00`, low `96.00`, volume `40`, cap `20`):
   - Line 1 (`buy 6 limit 98.00`): `open = 99.00 > 98.00`, `low = 96.00 <= 98.00`, triggers intraday at **`98.00`**. Fills `6`. Remaining cap `14`. Order complete.
   - Line 2 (`sell 5 stop 97.50`): `open = 99.00 > 97.50`, `low = 96.00 <= 97.50`, triggers intraday at **`97.50`**. Fills `5`. Remaining cap `9`. Order complete.

Output:

```
2024-01-03 buy 6 95.00
2024-01-03 buy 4 95.00
2024-01-05 buy 6 98.00
2024-01-05 sell 5 97.50
```

## How it is tested

The test runs your program on the worked example, an empty `ORDERS` file, a single-bar `BARS` file, a full matrix covering gap-through, exact-open touch, intraday touch, and miss for all four conditional order types, unsorted bars with cross-date priority and a zero-volume bar plus a partially filled stop order, the `100 * 29 // 100` integer-floor case, `PERCENT = 1` rounding caps to `0` then `1`, and a seeded random run of 80 bars and 90 shuffled orders at `PERCENT = 20`.

## Common mistakes

- Filling limit orders at the limit price `L` even when the bar gaps through `L` (`open` is better).
- Converting a partially filled (or zero-cap) limit or stop order into a market order on the next bar instead of requiring its price condition again.
- Applying the volume cap separately to **each order** instead of sharing one cap across all triggered orders on the bar.
- Computing the cap with floating point (`int(volume * (percent / 100))`), which loses 1 share on pairs like `volume = 100, percent = 29`.
- Printing a zero-quantity fill when `remaining_cap` is `0`.
- Sorting active orders only by file line instead of `(decision_date, file_line)`.
- Using strict `<` / `>` instead of `<=` / `>=` when a bar touches the limit or stop price exactly.

## How real systems do it

An order book is the list of buy and sell orders at a venue, and the matching engine uses that list to decide what executes (Wikipedia, Order book). A daily bar hides the order in which trades happened inside the day. Backtesters approximate fills from the bar's open, high, low and close, and a volume cap that is a percent of the bar's volume is a simple guard against filling more than the market could have traded. When a stop price is reached the stop order becomes a market order, so in a fast market it may not fill near the stop price (Wikipedia, Stop-loss order). That is why a gap through the stop fills at the open here. The trade-off is that bar-level fills are cheap to simulate but cannot show the sequence of trades within the day.

## Explain it back

In your own words: why should a buy limit fill at `open` when a bar gaps down below the limit price, while a sell stop also fills at `open` when a bar gaps down below the stop price?
