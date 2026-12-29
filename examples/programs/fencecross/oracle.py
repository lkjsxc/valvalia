"""Independent whole-route interval sets with exact rational endpoints."""
from bisect import bisect_right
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


def trace(mode, yards, points, gap=6, dwell=3, bins=(), done=True):
    opens = []
    events = []
    gaps = [(p[0], q[0]) for p, q in zip(points, points[1:]) if q[0] - p[0] > gap]
    out = [f"gap {p} {q}" for p, q in gaps]
    for name, rects in yards.items():
        for a, b in allowed(rects, points, gap):
            reason = "left"
            if b == points[-1][0]:
                reason = "finish"
            if b in dict(gaps):
                reason = "gap"
            if reason == "finish" and not done:
                opens.append(f"open {name} {fmt(a)} {int(b-a>=dwell)}")
                events.append((a, name, 0))
                if a+dwell < b:
                    events.append((a+dwell, name, 1))
                continue
            out.append(f"visit {name} {fmt(a)} {fmt(b)} {fmt(b-a)} {reason}")
            if mode != "visits":
                events.extend([(a, name, 0), (b, name, 2)])
                if b-a >= dwell:
                    events.append((a+dwell, name, 1))
    kinds = ["entry", "threshold", "exit"]
    out += [f"event {fmt(t)} {z} {kinds[k]}" for t, z, k in sorted(events)]
    out.extend(opens)
    if done and mode in ("scan", "index"):
        for name, rects in yards.items():
            lengths = [(b-a, a) for a,b in allowed(rects, points, gap)]
            total = sum((d for d,_ in lengths), F(0))
            best = "- -"
            if lengths:
                length, start = max(lengths, key=lambda x: (x[0], -x[1]))
                best = f"{fmt(start)} {fmt(length)}"
            counts = [0] * (len(bins) + 1)
            for d,_ in lengths:
                counts[bisect_right(bins,d)] += 1
            qualifying = sum(d >= dwell for d,_ in lengths)
            out.append(f"total {name} {fmt(total)} {qualifying} {best} " + " ".join(map(str, counts)))
    return "|".join(out) or "empty"


def example(mode, yards, points, gap=6, dwell=3, bins=()):
    return (spec(mode, yards, gap, dwell, bins) + samples(points) + " finish",
            trace(mode, yards, points, gap, dwell, bins))


def visit_cases(full=False):
    for points in [[], [(3, 1, 1)], [(0, 1, 1), (1, 0, 1), (8, 1, 1), (10, 1, 1)],
                   [(1, 1, 1), (2, 1, 1), (10, 1, 1), (17, 1, 1)],
                   [(0, -1, 1), (3, 1, 1), (4, 2, 1), (6, 1, 1), (9, 0, 1)]]:
        yield example("visits", BAY, points)
    start, mid, end = (0, -1, 1), (3, 1, 1), (6, 3, 1)
    a = example("visits", BAY, [start, mid, end])
    b = example("visits", BAY, [start, end])
    assert a[1] == b[1]
    yield a
    yield b
    yield example("visits", MAP, [start, mid, end, (11, 7, 1), (21, 0, 1)])
    grid = list(product((-1, 1, 3), repeat=2)) if full else [(-1, 1), (1, 1), (2, 1)]
    for a, b, c in product(grid, repeat=3):
        yield example("visits", BAY, [(0, *a), (2, *b), (5, *c)])


def dwell_cases():
    yards = {"zen": [SQUARE], "ace": [SQUARE]}
    for points in [[(0, -1, 1), (6, 3, 1)], [(0, 1, 1), (1, 1, 1), (3, 1, 1)],
                   [(0, 1, 1), (2, 1, 1), (9, 1, 1), (15, 1, 1)],
                   [(0, 2, 1), (6, 0, 1), (12, 2, 1)]]:
        yield example("trace", yards, points)


def questions():
    for points in [[], [(0, -1, 1), (6, 3, 1), (12, -1, 1)],
                   [(0, 0, 1), (1, 1, 1), (8, 1, 1), (10, 1, 1), (17, 1, 1), (20, 1, 1)],
                   [(0, -1, 1), (5, 3, 1), (9, -2, 1), (15, 7, 1)]]:
        yield example("scan", MAP | BAY, points, bins=(1, 2, 3, 4))
    # The product of different prime denominators does not fit a word.
    pts = [(0, -1, 1)]
    for i, d in enumerate([503, 509, 521, 523, 541, 547, 557, 563]):
        pts.extend([(9*i+8, -250, 1), (9*i+9, d-250, 1)])
    yield example("scan", BAY, pts)


def index_cases():
    rects = [("+", i, i, i+4, i+4) for i in range(-100, 100, 7)]
    for zones, points in [
        ({"depot": rects}, [(0, -130, -130), (6, 130, 130)]),
        (MAP, [(0, 9, 2), (6, -1, 2), (8, 1, 1), (22, 1, 1), (24, 7, 1)]),
        (BAY, [(0, 1, 1), (1, 2, 1), (2, 4, 1), (3, 5, 1)]),
        (MAP, [(0, 0, -4), (3, 1, 3), (6, 7, 0), (9, 3, 1)])]:
        for mode in ("scan", "index"):
            yield example(mode, zones, points, bins=(1, 3))


def streaming(yards, batches, mode="live", fixes=None):
    request = spec(mode, yards, bins=(1, 3))
    points, output, seen = [], [], set()
    for i, batch in enumerate(batches):
        final = i == len(batches) - 1
        points += batch
        request += samples(batch) + (" finish" if final else " cut")
        output.append("finish" if final else f"batch {len(points)}")
        snapshot = trace("scan", yards, points, bins=(1, 3), done=final)
        for record in snapshot.split("|"):
            if record != "empty" and record not in seen:
                output.append(record)
                if not record.startswith("open "):
                    seen.add(record)
        if fixes and i in fixes:
            t,x,y = fixes[i]
            request += f" fix {t} {x} {y}"
            if t not in {p[0] for p in points}:
                output.append(f"rejected {t}")
                continue
            points = [(t,x,y) if pt[0]==t else pt for pt in points]
            output.append(f"replace {t}")
            seen.clear()
            snapshot = trace("scan", yards, points, bins=(1, 3), done=False)
            if snapshot != "empty":
                for record in snapshot.split("|"):
                    output.append(record)
                    if not record.startswith("open "):
                        seen.add(record)
    return request, "|".join(output)


def live_cases():
    groups = {"zen": [SQUARE], "ace": [("+", 2, 0, 5, 2)]}
    for batches in [
        [[], [], []],
        [[(0, 1, 1)], [], [(3, 2, 1)], [(5, 4, 1)], []],
        [[(0, 1, 1), (3, 1, 1)], [], [(4, 1, 1)], [(11, 1, 1)], [(14, 1, 1)]],
        [[(0, 3, 1), (3, 2, 1)], [(6, 1, 1)], [(7, 1, 1)], []],
        [[(0, 3, 1), (3, 2, 1)], [(5, 3, 1)], []],
    ]:
        yield streaming(groups, batches)


def correction_cases(mode="live"):
    batches = [[(0, 1, 1), (2, 1, 1)], [(3, 1, 1)], [], [(6, 1, 1)], [(8, 1, 1)], []]
    for edits in [{3: (0, -1, 1)}, {3: (3, 5, 1)}, {4: (8, 4, 1)},
                  {1: (8, 2, 2), 3: (1, 0, 0)}, {3: (3, 5, 1), 4: (6, -1, 1)}]:
        yield streaming(BAY, batches, mode, edits)
