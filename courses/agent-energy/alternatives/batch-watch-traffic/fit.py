"""Stages 5 and 6: find the three rates from measurements, and check how good they are."""
from energy import load_json


def read_records(path):
    with open(path, encoding="utf-8") as file:
        return [[float(x) for x in line.split()] for line in file if line.strip()]


def solve(table):
    """Solve n equations in n unknowns. Each row is n factors and then the right-hand side."""
    n = len(table)
    for col in range(n):
        best = max(range(col, n), key=lambda r: abs(table[r][col]))
        table[col], table[best] = table[best], table[col]
        for row in range(n):
            if row != col:
                factor = table[row][col] / table[col][col]
                table[row] = [a - factor * b for a, b in zip(table[row], table[col])]
    return [table[i][n] / table[i][i] for i in range(n)]


def fit(records):
    # Bring the columns to a similar size first, because K is far larger than C.
    scale = [max(r[i] for r in records) or 1.0 for i in range(3)]
    rows = [[r[i] / scale[i] for i in range(3)] + [r[3]] for r in records]
    table = [[sum(r[i] * r[j] for r in rows) for j in range(4)] for i in range(3)]
    return [x / s for x, s in zip(solve(table), scale)]


def run_fit(args):
    for name, value in zip(("eP", "eC", "eKV"), fit(read_records(args[0]))):
        print(name, value)


def run_score(args):
    c = load_json(args[0])
    records = read_records(args[1])
    guesses = [c["eP"] * p + c["eC"] * w + c["eKV"] * k for p, w, k, _ in records]
    real = [r[3] for r in records]
    errors = sorted(abs(g - e) / e * 100 for g, e in zip(guesses, real))
    middle = len(errors) // 2
    median = errors[middle] if len(errors) % 2 else (errors[middle - 1] + errors[middle]) / 2
    mean = sum(real) / len(real)
    missed = sum((e - g) ** 2 for g, e in zip(guesses, real))
    spread = sum((e - mean) ** 2 for e in real)
    print("median_error", median)
    print("r2", 1 - missed / spread)
