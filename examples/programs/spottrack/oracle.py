"""Exact extrapolation in physical units."""
from fractions import Fraction


def encode(mode, rows):
    return mode + "".join("|" + " ".join(map(str, [i, *(n for p in row for n in p)]))
                          for i, row in enumerate(rows))


def position(path, now):
    t, _, x, y, _ = path[-1]
    if len(path) == 1:
        return Fraction(x), Fraction(y)
    s, _, a, b, _ = path[-2]
    slope = Fraction(now - t, t - s)
    return x + (x - a) * slope, y + (y - b) * slope


def fmt(q):
    return f"{q.numerator}/{q.denominator}"


def trace(rows):
    path, out = [], []
    for n, row in enumerate(rows):
        if path:
            x, y = position(path, n)
            out.append(f"predict {n} 1 {fmt(x)} {fmt(y)}\n")
        if row:
            path.append((n, *row[0], 0))
    return "".join(out)


def predictions():
    for rows in [
        [[(0, 0, 4)], [(1, 3, 4)], [], [(3, 9, 4)]],
        [[], [(5, -3, -5)], [], [(2, -2, -8)], []],
        [[(2, 4, 4)], [(1, -5, -5)], [(3, 2, 0)], []],
    ]:
        yield encode("predict", rows), trace(rows)
    yield "predict|0 1 3 4|1|2|3", "error 4 1 closed\n"
    yield "predict|0 1 1 1 2 2 2", "error 1 5 single\n"
