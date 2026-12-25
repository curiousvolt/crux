"""Stage 1: bars. `bars IN` cleans an OHLCV CSV and prints valid rows sorted by date."""
import csv
import datetime
import io
import math
import re

from crux_test import Fail

HEADER = "date,open,high,low,close,volume"
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
INT_RE = re.compile(r"\d+")
LINE_RE = re.compile(r"\d{4}-\d{2}-\d{2} \d+\.\d{2} \d+\.\d{2} \d+\.\d{2} \d+\.\d{2} \d+")


def cut_lines(lines, limit=14):
    lines = list(lines)
    text = "\n".join(lines[:limit])
    if len(lines) > limit:
        text += f"\n... ({len(lines)} lines in total)"
    return text if lines else "(nothing)"


def expected_bars(csv_text):
    rows = {}
    reader = csv.reader(io.StringIO(csv_text, newline=""))
    next(reader, None)
    for row in reader:
        if len(row) != 6:
            continue
        date_s, open_s, high_s, low_s, close_s, vol_s = (field.strip() for field in row)
        if not DATE_RE.fullmatch(date_s):
            continue
        try:
            datetime.date.fromisoformat(date_s)
        except ValueError:
            continue
        try:
            open_p = float(open_s)
            high_p = float(high_s)
            low_p = float(low_s)
            close_p = float(close_s)
        except ValueError:
            continue
        if not all(math.isfinite(p) and p > 0.0 for p in (open_p, high_p, low_p, close_p)):
            continue
        if not INT_RE.fullmatch(vol_s):
            continue
        volume = int(vol_s)
        if high_p < max(open_p, close_p, low_p) or low_p > min(open_p, close_p):
            continue
        rows[date_s] = (open_p, high_p, low_p, close_p, volume)
    return [
        f"{d} {o:.2f} {h:.2f} {l:.2f} {c:.2f} {v}"
        for d, (o, h, l, c, v) in sorted(rows.items())
    ]


def check(ctx, index, label, csv_text):
    path = ctx.write(f"bars_{index}.csv", csv_text.encode("utf-8"))
    ran = f"bars {path.name}"
    res = ctx.run("bars", path, about=label)
    lines = res.lines()
    for line_no, line in enumerate(lines, 1):
        if not LINE_RE.fullmatch(line):
            raise Fail(
                f"`{ran}` printed a line in the wrong format for {label} "
                f"(line {line_no}: {line[:80]!r}).",
                "date open high low close volume (prices with 2 decimals, single spaces)",
                cut_lines(lines),
            )
    want = expected_bars(csv_text)
    if lines == want:
        return
    if sorted(lines) == sorted(want):
        raise Fail(
            f"`{ran}` printed the right rows for {label}, but not sorted by date.",
            cut_lines(want),
            cut_lines(lines),
        )
    first = next((i for i in range(min(len(lines), len(want))) if lines[i] != want[i]), None)
    if first is not None:
        got_date = lines[first].split()[0]
        want_date = want[first].split()[0]
        if got_date == want_date:
            detail = (
                f"Line {first + 1} has date `{got_date}` with different values. "
                "For duplicate dates, the last VALID row must win (and an invalid row must not erase an earlier valid one)."
            )
        else:
            detail = f"Line {first + 1} should be `{want[first]}` but is `{lines[first]}`."
    elif len(lines) < len(want):
        detail = f"Your output stopped after {len(lines)} lines, but {len(want)} valid rows were expected."
    else:
        detail = f"Your output has {len(lines)} lines, but only {len(want)} valid rows were expected."
    raise Fail(
        f"`{ran}` gave the wrong bars for {label}. {detail}",
        cut_lines(want),
        cut_lines(lines),
    )


def make_valid_row(rng, date_s):
    a = rng.randint(500, 50000)
    b = rng.randint(500, 50000)
    open_c = a
    close_c = b
    low_c = max(1, min(open_c, close_c) - rng.randint(0, 500))
    high_c = max(open_c, close_c) + rng.randint(0, 500)
    vol = rng.choice([0, rng.randint(1, 5000000)])
    # Mix exact 2-decimal, 1-decimal, and integer formatting to test output formatting.
    def fmt(cents):
        if cents % 100 == 0:
            return str(cents // 100)
        if cents % 10 == 0:
            return f"{cents / 100:.1f}"
        return f"{cents / 100:.2f}"

    return f"{date_s},{fmt(open_c)},{fmt(high_c)},{fmt(low_c)},{fmt(close_c)},{vol}"


def corrupt_row(rng, date_s):
    kind = rng.randrange(15)
    valid = make_valid_row(rng, date_s).split(",")
    if kind == 0:
        # Missing field
        return ",".join(valid[:5])
    if kind == 1:
        # Extra field
        return ",".join(valid + ["999"])
    if kind == 2:
        # Blank line
        return ""
    if kind == 3:
        # Impossible date
        valid[0] = rng.choice(["2023-02-29", "2024-13-01", "2024-04-31", "2024-00-10", "2024-01-32", "20240105", "bad-date"])
        return ",".join(valid)
    if kind == 4:
        # Non-numeric price
        valid[rng.randint(1, 4)] = rng.choice(["abc", "", "N/A"])
        return ",".join(valid)
    if kind == 5:
        # Non-finite price
        valid[rng.randint(1, 4)] = rng.choice(["nan", "NaN", "inf", "-inf", "Infinity"])
        return ",".join(valid)
    if kind == 6:
        # Zero or negative price
        valid[rng.randint(1, 4)] = rng.choice(["0", "0.00", "-1.25", "-0.01"])
        return ",".join(valid)
    if kind == 7:
        # Negative volume
        valid[5] = str(-rng.randint(1, 1000))
        return ",".join(valid)
    if kind == 8:
        # Non-integer volume
        valid[5] = rng.choice(["10.5", "100.0", "1e4", "vol", ""])
        return ",".join(valid)
    if kind == 9:
        # high < open
        valid[1] = "110.00"
        valid[2] = "105.00"
        valid[3] = "99.00"
        valid[4] = "100.00"
        return ",".join(valid)
    if kind == 10:
        # high < close
        valid[1] = "100.00"
        valid[2] = "105.00"
        valid[3] = "99.00"
        valid[4] = "110.00"
        return ",".join(valid)
    if kind == 11:
        # high < low
        valid[1] = "100.00"
        valid[2] = "95.00"
        valid[3] = "98.00"
        valid[4] = "100.00"
        return ",".join(valid)
    if kind == 12:
        # low > open
        valid[1] = "95.00"
        valid[2] = "110.00"
        valid[3] = "98.00"
        valid[4] = "105.00"
        return ",".join(valid)
    if kind == 13:
        # low > close
        valid[1] = "105.00"
        valid[2] = "110.00"
        valid[3] = "98.00"
        valid[4] = "95.00"
        return ",".join(valid)
    # Empty field inside 6 columns
    valid[rng.randint(0, 5)] = ""
    return ",".join(valid)


def run(ctx):
    rng = ctx.rng

    worked = "\n".join([
        HEADER,
        "2024-01-03,102,105.5,101,104.25,2000",
        "2024-01-02,100,101,99,100.5,1000",
        "2024-01-02,100,98,99,100,1000",
        "2023-02-29,100,102,99,101,500",
        "2024-01-02,100.1,102,99.5,101.75,1500",
    ]) + "\n"

    all_bad = "\n".join([
        HEADER,
        "",
        "2024-01-01,10,12,9,11",
        "2024-01-01,10,12,9,11,5,extra",
        "2023-02-29,10,12,9,11,5",
        "2024-13-01,10,12,9,11,5",
        "2024-04-31,10,12,9,11,5",
        "20240105,10,12,9,11,5",
        "2024-01-02,nan,12,9,11,5",
        "2024-01-02,10,inf,9,11,5",
        "2024-01-02,10,12,-inf,11,5",
        "2024-01-02,10,12,9,abc,5",
        "2024-01-02,0,12,9,11,5",
        "2024-01-02,10,12,-1,11,5",
        "2024-01-02,10,12,9,11,-1",
        "2024-01-02,10,12,9,11,10.5",
        "2024-01-02,10,12,9,11,100.0",
        "2024-01-02,12,11,9,10,5",
        "2024-01-02,10,11,9,12,5",
        "2024-01-02,10,12,11,11.5,5",
        "2024-01-02,11.5,12,11,10,5",
        "2024-01-02,10,8,9,10,5",
    ]) + "\n"

    valid_edges = "\n".join([
        HEADER,
        "2024-02-29,50,50,50,50,0",
        "2023-12-31,100.5,102,99.25,100,10",
        "2024-01-01,100,105,98,99.5,250",
        "2024-02-29,51,55,50.5,54.25,0",
        "2024-02-29,51,49,50,51,100",
    ]) + "\n"

    windows_crlf = "\r\n".join([
        HEADER,
        "2024-05-02,12.5,15,12,14.75,300",
        "2024-05-01,10,11.2,9.8,10.4,0",
        "2024-05-02,bad,15,12,14.75,300",
    ]) + "\r\n"

    ohlc_edge = "\n".join([
        HEADER,
        "2024-03-01,10,12,9,11,100",
        "2024-03-02,12,11,9,10,100",
        "2024-03-03,10,11,9,12,100",
        "2024-03-04,10,8,9,10,100",
        "2024-03-05,9,12,10,11,100",
        "2024-03-06,11,12,10,9,100",
        "2024-03-07,10,10,10,10,0",
    ]) + "\n"

    # Random shuffled mix of valid rows, duplicate dates, and every corruption type.
    start = datetime.date(2023, 12, 15)
    date_pool = [(start + datetime.timedelta(days=rng.randint(0, 420))).isoformat() for _ in range(60)]
    date_pool.append("2024-02-29")
    rand_rows = [make_valid_row(rng, rng.choice(date_pool)) for _ in range(180)]
    rand_rows += [corrupt_row(rng, rng.choice(date_pool)) for _ in range(80)]
    rng.shuffle(rand_rows)
    rand_csv = "\n".join([HEADER] + rand_rows) + "\n"

    # Force a sequence where a valid row is replaced by another valid row, then followed by an invalid row.
    dup_seq = "\n".join([
        HEADER,
        "2024-06-10,100,105,95,102,100",
        "2024-06-10,200,205,195,202,200",
        "2024-06-10,300,305,295,302,-5",
        "2024-06-11,50,60,40,nan,10",
        "2024-06-11,50,60,40,55,10",
    ]) + "\n"

    cases = [
        ("the worked example with duplicates and bad rows", worked),
        ("a CSV with only a header row (should print nothing)", HEADER + "\n"),
        ("a CSV where every row is invalid (should print nothing)", all_bad),
        ("leap day, flat bars, zero volume, and invalid duplicate after valid", valid_edges),
        ("a CSV with Windows CRLF line endings", windows_crlf),
        ("every OHLC bound violation and a flat bar", ohlc_edge),
        ("duplicate-date precedence (valid -> valid -> invalid, invalid -> valid)", dup_seq),
        ("260 shuffled random valid, duplicate, and corrupted rows", rand_csv),
    ]
    for index, (label, csv_text) in enumerate(cases):
        check(ctx, index, label, csv_text)
