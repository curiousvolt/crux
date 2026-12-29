"""Shared by the decision stages (6, 9 and 10): counting costs, and the files they are measured on."""
import os
from pathlib import Path

import crux_test
from crux_test import Fail

crux_test.COUNTING = Path(__file__).resolve().parent / "counting"  # this course's own counter; see its first lines


def counted(ctx, count, *args, about=None, searches=False):
    """Like ctx.run(count="steps" or "memory"). args[1] must be the path of the input file. The result has .steps and
    .searches, or .memory. The time limit is long, because counting is slow and the count itself has a limit."""
    extra = {"CRUX_INPUT": str(Path(args[1]).resolve())}
    if searches:
        extra["CRUX_COUNT_SEARCHES"] = "1"
    os.environ.update(extra)
    try:
        return ctx.run(*args, count=count, about=about, timeout=120)
    finally:
        for name in extra:
            del os.environ[name]


# ---------------------------------------------------------------- files

PATHS = ["/", "/index.html", "/cart", "/cart/add", "/product/%d", "/product/%d/reviews", "/search?q=%s",
         "/static/app.js", "/static/style.css", "/login", "/checkout", "/api/stock/%d"]
BROWSERS = ["Mozilla/5.0 (Windows NT 10.0; Win64; x64) Firefox/128.0",
            "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) Safari/604.1",
            "Mozilla/5.0 (X11; Linux x86_64) Chrome/126.0", "curl/8.5.0"]
GOODS = ["lamp", "chair", "desk", "sofa", "mirror", "shelf", "carpet", "clock"]
PROGRAMS = ["web", "db", "cache", "queue", "mail", "search", "backup", "proxy", "auth", "report"]


def access_log(rng, size):
    """Lines of a web server: visitors, times, pages and browsers."""
    visitors = [".".join(str(rng.randrange(1, 255)) for _ in range(4)) for _ in range(40)]
    seconds, lines, written = 8 * 3600, [], 0
    while written < size:
        seconds += rng.randrange(0, 4)
        page = rng.choice(PATHS)
        if "%d" in page:
            page %= rng.randrange(1000, 9999)
        elif "%s" in page:
            page %= rng.choice(GOODS)
        line = (f"{rng.choice(visitors)} - - [12/Mar/2026:{seconds // 3600:02}:{seconds // 60 % 60:02}:{seconds % 60:02} "
                f'+0000] "GET {page} HTTP/1.1" {rng.choice([200, 200, 200, 200, 304, 404, 500])} '
                f'{rng.randrange(200, 60000)} "{rng.choice(BROWSERS)}"\n')
        lines.append(line)
        written += len(line)
    return "".join(lines).encode()[:size]


def status_table(rng, size):
    """Lines of a table whose columns are filled up with spaces."""
    seconds, lines, written = 8 * 3600, [], 0
    while written < size:
        clock = f"{seconds // 3600:02}:{seconds // 60 % 60:02}:{seconds % 60:02}"
        seconds += rng.randrange(1, 4)
        name = f"{rng.choice(PROGRAMS)}-{rng.randrange(1, 30)}"
        memory, traffic = rng.randrange(10 ** rng.randrange(1, 7)), rng.randrange(10 ** rng.randrange(1, 9))
        line = f"{clock:<40}{name:<60}{memory:>40}{traffic:>60}\n"
        lines.append(line)
        written += len(line)
    return "".join(lines).encode()[:size]


def letters(rng, parts):
    """Random bytes in parts of the given sizes. Each part uses 32 of the 256 byte values, and the parts take turns
    with eight such sets. So a byte can be any of 32 values with equal chance: no program can store it in fewer than
    5 bits."""
    values = rng.sample(range(256), 256)
    return b"".join(bytes(rng.choices(values[32 * (n % 8):32 * (n % 8) + 32], k=size)) for n, size in enumerate(parts))
