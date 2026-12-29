"""Independent whole-route interval sets with exact rational endpoints."""
from fractions import Fraction as F
from itertools import product


def fmt(t):
    return f"{t.numerator}/{t.denominator}"


def axis(lo, hi, a, b, k, closed):
    t, v = a[0], a[k]
    dt, dv = b[0] - t, b[k] - v
    if dv == 0:
        within = lo <= v <= hi if closed else lo < v < hi
        return (F(t), F(b[0])) if within else None
    return sorted(t + F(dt * (bound - v), dv) for bound in (lo, hi))


def rectangle(rect, a, b):
    sign, left, low, right, high = rect
    xs = axis(left, right, a, b, 1, sign == "-")
    ys = axis(low, high, a, b, 2, sign == "-")
    if xs and ys:
        lo, hi = max(a[0], xs[0], ys[0]), min(b[0], xs[1], ys[1])
        if lo < hi:
            return F(lo), F(hi)


SQUARE = ("+", 0, 0, 2, 2)
BAY = {"bay": [SQUARE]}


def spec(mode, yards, gap=6, dwell=3, bins=()):
    s = f"{mode} {gap} {dwell}" + "".join(f" b {n}" for n in bins)
    for name, rects in yards.items():
        s += " z " + name
        for rect in rects:
            s += " " + " ".join(map(str, rect))
    return s


def samples(points):
    return "".join(f" p {t} {x} {y}" for t, x, y in points)


def edge_cases(full=False):
    grid = range(-1, 4) if full else (-1, 1, 3)
    pairs = list(product(product(grid, repeat=2), repeat=2))
    if not full:
        pairs.extend([((-1, 1), (1, -1)), ((0, 1), (2, 1)), ((0, -1), (0, 3)),
                      ((1, 2), (1, 2)), ((1, 2), (1, 0)), ((3, 3), (2, 2))])
    for u, v in pairs:
        a, b = (7, *u), (13, *v)
        part = rectangle(SQUARE, a, b)
        answer = "empty"
        if part:
            l, r = part
            answer = f"piece bay {fmt(l)} {fmt(r)} {int(l == a[0])} {int(r == b[0])}"
        yield spec("edges", BAY) + samples([a, b]) + " finish", answer


def union(intervals):
    result = []
    for a, b in sorted(intervals):
        if result and a <= result[-1][1]:
            prev, end = result.pop()
            result.append((prev, max(end, b)))
        else:
            result.append((a, b))
    return result


def allowed(rects, points, gap):
    sets = {"+": [], "-": []}
    for rect in rects:
        for a, b in zip(points, points[1:]):
            if b[0] - a[0] <= gap and (part := rectangle(rect, a, b)):
                sets[rect[0]].append(part)
    result = union(sets["+"])
    for lo, hi in union(sets["-"]):
        after = []
        for left, right in result:
            if left < lo:
                after.append((left, min(right, lo)))
            if right > hi:
                after.append((max(left, hi), right))
        result = after
    return result


MAP = {
    "west": [SQUARE, ("+", 2, 0, 6, 2), ("+", 4, 0, 7, 4), ("-", 1, 0, 3, 1)],
    "east": [("+", 1, -1, 3, 3), ("+", 4, 0, 8, 4), ("-", 2, 0, 6, 2)],
    "pond": [("+", 0, 1, 8, 3), ("-", 1, 2, 4, 3), ("-", 3, 1, 6, 3)],
}


def yard_cases():
    for x, y, u, v in [(-1, t, 9, t) for t in range(5)] + [(8, 4, -1, -1), (3, -2, 3, 5)]:
        points = [(0, x, y), (6, u, v)]
        parts = [f"piece {name} {fmt(a)} {fmt(b)}" for name, rects in MAP.items()
                 for a, b in allowed(rects, points, 6)]
        yield spec("yards", MAP) + samples(points) + " finish", "|".join(parts) or "empty"
