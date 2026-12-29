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


def distances(p, row, radius):
    x, y = p
    costs = {k: (a-x)**2 + (b-y)**2 for k, a, b in row}
    return {k: v for k, v in costs.items() if v <= radius**2}


def allowed(track, choices):
    return "".join(f"allow {track} {k} {fmt(v)}\n"
                   for k, v in sorted(choices.items(), key=lambda kv: kv[::-1]))


def edges():
    for radius, rows in [
        (5, [[(0, 0, 0)], [(7, 3, 4), (2, 5, 1), (1, -5, 0), (3, 2, 2)]]),
        (1, [[(5, -1, 1)], [], [(8, 0, 0)], [(2, 0, -1), (3, 2, -1)]]),
        (0, [[(4, 1, 1)], [(1, 1, 1), (2, 1, 2)]]),
        (100000, [[(0, -10000, 0)], [(0, 10000, 0)], [], [(0, -10000, 0)]]),
    ]:
        n = len(rows) - 1
        p = position([(i, *row[0], 0) for i, row in enumerate(rows[:-1]) if row], n)
        yield encode(f"edges {radius}", rows), (f"predict {n} 1 {fmt(p[0])} {fmt(p[1])}\n"
                                               + allowed(1, distances(p, rows[-1], radius)))
    for r in (-1, 100001):
        yield f"edges {r}|0", "error 0 2 radius\n"
    yield "edges 1|0|1", "error 2 1 history\n"
