"""Stage 13: sizing. `size BARS SIGNALS MAXPOS COST` turns probabilities into target weights, trades towards them by a
rule of the learner's own, and reports net returns.

The decision is when to trade, and how far. Three costs pull against each other: what the trading costs, how far the
position is from its target, and how many orders somebody has to check. The numbers that do not depend on the rule are
checked first, line by line."""
import datetime
import re

from crux_test import Fail

HEADER = "date,open,high,low,close,volume"
BAR_LINE_RE = re.compile(r"\d{4}-\d{2}-\d{2} -?\d+\.\d{6} -?\d+\.\d{6} \d+\.\d{6} -?\d+\.\d{6}")
RET_LINE_RE = re.compile(r"total_return (-?\d+\.\d{6})")
TURN_LINE_RE = re.compile(r"total_turnover (\d+\.\d{6})")
TOL = 0.000002


def cut_lines(lines, limit=14):
    lines = list(lines)
    text = "\n".join(lines[:limit])
    if len(lines) > limit:
        text += f"\n... ({len(lines)} lines in total)"
    return text if lines else "(nothing)"


def format_bars_csv(bars):
    rows = [HEADER]
    for date_s, open_p, high_p, low_p, close_p, vol in bars:
        rows.append(f"{date_s},{open_p:.2f},{high_p:.2f},{low_p:.2f},{close_p:.2f},{vol}")
    return "\n".join(rows) + "\n"


def format_signals(signals):
    if not signals:
        return ""
    return "\n".join(f"{d} {p:.6f}" for d, p in signals) + "\n"


def targets(bars, signals_list, max_pos):
    """The target weight of each decision bar: the signal, scaled, or 0 where there is none."""
    signals = {d: float(f"{p:.6f}") for d, p in signals_list}
    return [max(-1.0, min(1.0, 2.0 * signals.get(b[0], 0.5) - 1.0)) * max_pos for b in bars[:-2]]


def read_run(ctx, index, label, bars, signals_list, max_pos, cost_bps):
    """Run `size`, check every number that does not depend on the trading rule, and return the lines and weights."""
    bars_path = ctx.write(f"bars_{index}.csv", format_bars_csv(bars).encode("utf-8"))
    sig_path = ctx.write(f"signals_{index}.txt", format_signals(signals_list).encode("utf-8"))
    mp_arg = f"{max_pos:g}"
    cost_arg = f"{cost_bps:g}"
    ran = f"size {bars_path.name} {sig_path.name} {mp_arg} {cost_arg}"
    lines = ctx.run("size", bars_path, sig_path, mp_arg, cost_arg, about=label).lines()
    want = targets(bars, signals_list, max_pos)
    if len(lines) != len(want) + 2:
        raise Fail(f"`{ran}` printed {len(lines)} lines for {label}, expected {len(want) + 2}.",
                   f"{len(want)} decision bars and 2 summary lines", cut_lines(lines))

    rate = cost_bps / 10000.0
    weights, nets, previous, turned = [], [], 0.0, 0.0
    for t, (line, target) in enumerate(zip(lines, want)):
        def bad(what, expected, got, hint=""):
            raise Fail(f"`{ran}` printed {what} {got:.6f} on line {t + 1} ({bars[t][0]}) for {label}, expected "
                       f"{expected:.6f}.{hint}", f"{expected:.6f}", line)

        if not BAR_LINE_RE.fullmatch(line):
            raise Fail(f"`{ran}` printed line {t + 1} in the wrong format for {label}: {line[:80]!r}.",
                       "date target weight turnover net (6 decimal places, turnover >= 0)", cut_lines(lines))
        date_s, *numbers = line.split()
        got_target, weight, turnover, net = map(float, numbers)
        if date_s != bars[t][0]:
            raise Fail(f"`{ran}` printed date {date_s} on line {t + 1} for {label}, expected {bars[t][0]}.",
                       bars[t][0], line)
        if abs(got_target - target) > TOL:
            bad("target", target, got_target)
        if abs(weight) > max_pos + TOL:
            raise Fail(f"`{ran}` printed weight {weight:.6f} on line {t + 1} ({date_s}) for {label}. MAXPOS is {mp_arg}.",
                       f"a weight between -{mp_arg} and {mp_arg}", line)
        change = abs(weight - previous)
        if abs(turnover - change) > TOL:
            bad("turnover", change, turnover, " Turnover is charged on the full weight rather than on the change in weight."
                if abs(turnover - abs(weight)) <= TOL else "")
        gross = weight * (bars[t + 2][1] / bars[t + 1][1] - 1.0)
        if abs(net - (gross - rate * change)) > TOL:
            hint = ""
            if abs(net - gross) <= TOL:
                hint = " Net return equals gross return: no cost was deducted."
            elif abs(net - (weight * (bars[t + 1][1] / bars[t][1] - 1.0) - rate * change)) <= TOL:
                hint = " The return earned starts before the order could be filled."
            bad("net", gross - rate * change, net, hint)
        weights.append(weight)
        nets.append(net)
        previous = weight
        turned += turnover

    equity = 1.0
    for net in nets:
        equity *= 1.0 + net
    slack = TOL + 1e-6 * len(nets)  # the numbers above were read back with 6 decimals
    for line, pattern, name, value in ((lines[-2], RET_LINE_RE, "total_return", equity - 1.0),
                                       (lines[-1], TURN_LINE_RE, "total_turnover", turned)):
        found = pattern.fullmatch(line)
        if not found:
            raise Fail(f"`{ran}` printed an invalid summary line for {label}.", f"{name} {value:.6f}", line)
        if abs(float(found.group(1)) - value) > slack:
            hint = ""
            if name == "total_return" and abs(float(found.group(1)) - sum(nets)) <= slack:
                hint = " It is the sum of the net returns, not their compounded product."
            raise Fail(f"`{ran}` printed `{line}` for {label}, but the lines above it give {value:.6f}.{hint}",
                       f"{name} {value:.6f}", line)
    return lines, weights


def no_look_ahead(ctx, bars, signals_list, max_pos, cost_bps):
    """Cut the files off after a decision bar: the lines up to it must stay as they were."""
    label = "120 bars with a signal on each"
    full, _ = read_run(ctx, "full", label, bars, signals_list, max_pos, cost_bps)
    for last in (30, 31, 45, 77, 100, 101):  # the last decision bar that is left
        cut, _ = read_run(ctx, f"cut_{last}", f"the first {last + 3} bars of these 120", bars[:last + 3],
                          signals_list[:last + 1], max_pos, cost_bps)
        for t in range(last + 1):
            if cut[t] != full[t]:
                raise Fail(f"Look-ahead: `size` gave another line for {bars[t][0]} after I removed the signals of the days "
                           f"after {bars[last][0]}. A weight may depend only on what was known at that close.",
                           cut[t], full[t])


# --- the decision: when to trade ---
COST = 10                 # basis points of the traded amount
SIZE = 0.5                # the opinion goes between +SIZE and -SIZE
COST_LIMIT = 200          # decision: basis points of the fund that may go into trading in a year
DISTANCE_LIMIT = 10       # decision: points of weight between the position and the target, on average
ORDERS_LIMIT = 104        # decision: orders in a year, each checked by hand
YEAR = 252
JUMPS = {"held": 23, "moving": 1, "changes": 32, "jitter": 0.08}  # a new opinion every 23 days, from one day to the next
DRIFT = {"held": 60, "moving": 40, "changes": 7, "jitter": 0.04}  # it takes 40 days to turn, then stays for 60


def invented_signal(rng, held, moving, changes, jitter):
    """Target weights: an opinion of +SIZE or -SIZE, and jitter around it that averages to zero in each stretch."""
    out, side = [], SIZE
    for change in range(changes + 1):
        stretches = [[side] * held]
        if change < changes:
            stretches.append([side - 2 * side * (i + 1) / moving for i in range(moving - 1)])
        for stretch in stretches:
            shake = [max(-2.5, min(2.5, rng.gauss(0, 1))) * jitter for _ in stretch]
            middle = sum(shake) / len(shake) if shake else 0
            out += [level + s - middle for level, s in zip(stretch, shake)]
        side = -side
    return out


def least_turnover(held, moving, changes, jitter, distance):
    """No rule can trade less if its weight is `distance` away from the target on average. In each stretch in which the
    opinion stays, the average weight is off by at least as much as the average distance allows; the weight has to get
    from one such average to the next. All of the distance may be spent in those stretches."""
    days = held * (changes + 1) + (moving - 1) * changes
    off = distance * days / held  # added up over the stretches
    return max(0.0, SIZE * (2 * changes + 1) - 2 * off)


def trading_rule(ctx, name, load):
    want = invented_signal(ctx.rng, **load)
    bars = steady_bars(ctx.rng, len(want) + 2)
    signals_list = [(b[0], (1 + w) / 2) for b, w in zip(bars, want)]
    want = targets(bars, signals_list, 1.0)
    _, weights = read_run(ctx, name.split()[-1], f"{len(want)} days in which {name}", bars, signals_list, 1.0, COST)
    turned = sum(abs(b - a) for a, b in zip([0.0] + weights, weights))
    orders = sum(abs(b - a) > TOL for a, b in zip([0.0] + weights, weights))
    distance = sum(abs(w - x) for w, x in zip(weights, want)) / len(want)
    floor = least_turnover(**load, distance=max(distance, DISTANCE_LIMIT / 100)) * COST * YEAR / len(want)
    ctx.measure(f"trading cost, {name}", turned * COST * YEAR / len(want), "bp a year", floor, COST_LIMIT,
                think="How much of this trading followed a new opinion, and how much followed the jitter?")
    ctx.measure(f"distance from the target, {name}", 100 * distance, "points", None, DISTANCE_LIMIT,
                think="On which days was your weight furthest from the target, and what did your rule wait for?")
    ctx.measure(f"orders, {name}", orders * YEAR / len(want), "a year", None, ORDERS_LIMIT,
                think="How many of these orders were small?")


def make_random_bars(rng, count, start_date):
    bars = []
    current = start_date
    price_c = rng.randint(5000, 15000)
    for _ in range(count):
        current += datetime.timedelta(days=rng.randint(1, 3))
        open_c = max(500, price_c + rng.randint(-400, 400))
        close_c = max(500, open_c + rng.randint(-400, 400))
        low_c = max(100, min(open_c, close_c) - rng.randint(10, 200))
        high_c = max(open_c, close_c) + rng.randint(10, 200)
        bars.append((current.isoformat(), open_c / 100.0, high_c / 100.0, low_c / 100.0, close_c / 100.0, rng.randint(100, 50000)))
        price_c = close_c
    return bars


def steady_bars(rng, count):
    """Bars whose open moves by about 2 percent a day, with no trend."""
    bars, day, price = [], datetime.date(2020, 1, 1), 100.0
    for _ in range(count):
        price = max(20.0, min(500.0, price * (1 + rng.gauss(0, 0.02))))
        open_p, close_p = round(price, 2), round(price * 1.001, 2)
        bars.append((day.isoformat(), open_p, close_p + 1, open_p - 1, close_p, 1000))
        day += datetime.timedelta(days=1)
    return bars


def run(ctx):
    rng = ctx.rng

    worked_bars = [
        ("2024-01-02", 100.00, 103.00, 99.00, 101.00, 1000),
        ("2024-01-03", 101.00, 105.00, 99.00, 104.00, 1000),
        ("2024-01-04", 110.00, 112.00, 108.00, 109.00, 1000),
        ("2024-01-05", 103.20, 107.00, 103.00, 105.00, 1000),
        ("2024-01-08", 106.59, 109.00, 104.00, 108.00, 1000),
    ]
    worked_signals = [
        ("2024-01-04", 0.25),
        ("2024-01-02", 0.75),
    ]

    hold_bars = make_random_bars(rng, 8, datetime.date(2024, 2, 1))
    hold_signals = [
        (hold_bars[0][0], 1.0),
        (hold_bars[1][0], 1.0),
        (hold_bars[2][0], 1.0),
        (hold_bars[3][0], 0.5),
        (hold_bars[4][0], 0.0),
        (hold_bars[5][0], 0.0),
        (hold_bars[6][0], 0.8),
        (hold_bars[7][0], 0.2),
    ]

    rand_bars = make_random_bars(rng, 40, datetime.date(2024, 3, 1))
    rand_signals = [(b[0], rng.random()) for b in rand_bars if rng.random() < 0.7]
    rng.shuffle(rand_signals)

    cases = [
        ("a small example (5 bars, unsorted signals, missing bar, MAXPOS=0.8, COST=25)", worked_bars, worked_signals, 0.8, 25.0),
        ("empty BARS (prints 0 total_return and 0 total_turnover)", [], [], 1.0, 10.0),
        ("too few bars (n=2, prints 0 totals)", worked_bars[:2], [("2024-01-02", 0.9)], 1.0, 10.0),
        ("empty SIGNALS file (stays flat)", worked_bars, [], 1.0, 15.0),
        ("repeated extreme signals and last-two-bar signals (MAXPOS=1, COST=20)", hold_bars, hold_signals, 1.0, 20.0),
        ("zero cost with leverage (MAXPOS=2, COST=0)", hold_bars, hold_signals, 2.0, 0.0),
        ("high cost (MAXPOS=0.5, COST=100)", hold_bars, hold_signals, 0.5, 100.0),
        ("40 random bars with shuffled partial signals (MAXPOS=1.5, COST=12.5)", rand_bars, rand_signals, 1.5, 12.5),
    ]
    for index, (label, bars, signals, max_pos, cost_bps) in enumerate(cases):
        read_run(ctx, index, label, bars, signals, max_pos, cost_bps)
    long_bars = steady_bars(rng, 120)
    no_look_ahead(ctx, long_bars, [(b[0], rng.random()) for b in long_bars], 1.0, 10.0)
    trading_rule(ctx, "the opinion jumps", JUMPS)
    trading_rule(ctx, "the opinion drifts", DRIFT)
