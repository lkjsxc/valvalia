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


def pairings(options, chosen=(), taken=frozenset()):
    if not options:
        yield chosen
        return
    for tag, c in options[0].items():
        if tag not in taken:
            yield from pairings(options[1:], chosen + ((tag, c),), taken | {tag})
    yield from pairings(options[1:], chosen + (None,), taken)


def score(items):
    hits = [p for p in items if p is not None]
    return -len(hits), sum(p[1] for p in hits), tuple(
        (0, p[0]) if p else (1, 0) for p in items)


def winner(options):
    return min(pairings(options), key=score)


def assignment(rows, radius):
    options = [distances((x, y), rows[1], radius) for _, x, y in sorted(rows[0])]
    remaining = {k for k, _, _ in rows[1]}
    out = []
    for i, item in enumerate(winner(options), 1):
        if item:
            k, c = item
            remaining.remove(k)
            out.append(f"match {i} {k} {fmt(c)}\n")
        else:
            out.append(f"miss {i}\n")
    for i, k in enumerate(sorted(remaining), len(options)+1):
        out.append(f"birth {i} {k}\n")
    return "".join(out)


def assignments():
    first = [(1, 1, 0), (2, 3, 0)]
    for rows in [
        [first, [(7, 2, 0), (8, -1, 0)]],
        [first, [(7, 3, 0), (8, 0, 0)]],
        [first, [(9, 2, 0), (-2, 2, 0)]],
        [first, [(9223372036854775807, 2, 0)]],
        [first, []], [[], first], [[], []],
    ]:
        yield encode("assign 2", rows), assignment(rows, 2)


def follow(rows, radius, mode="paths"):
    paths = {}
    gaps = {}
    out = []
    for n, row in enumerate(rows):
        points = {tag: (x, y) for tag, x, y in row}
        active = [i for i, h in paths.items() if n - h[-1][0] <= 2]
        predictions = [position(paths[i], n) for i in active]
        options = [distances(p, row, radius) for p in predictions]
        picks = winner(options)
        verbose = mode == "audit"
        if verbose:
            out.append(f"frame {n}\n")
            for i, (x, y), opts in zip(active, predictions, options):
                out.append(f"predict {n} {i} {fmt(x)} {fmt(y)}\n" + allowed(i, opts))
        retired = 0
        for i, choice in zip(active, picks):
            if choice:
                k, c = choice
                if verbose:
                    out.append(f"match {i} {k} {fmt(c)}\n")
                paths[i].append((n, k, *points.pop(k), c))
            else:
                gaps[i].append(n)
                if verbose:
                    out.append(f"miss {i}\n")
                if paths[i][-1][0] + 2 == n:
                    retired += 1
                    if verbose:
                        out.append(f"close {i}\n")
        for k, pt in sorted(points.items()):
            i = len(paths) + 1
            paths[i] = [(n, k, *pt, 0)]
            gaps[i] = []
            if verbose:
                out.append(f"birth {i} {k}\n")
        if mode in ("audit", "compact"):
            hits, cost, _ = score(picks)
            out.append(f"total {n} {-hits} {len(points)} {len(active)+hits} {retired} {fmt(cost)}\n")
    for i, h in paths.items():
        last = h[-1][0]
        state = "closed" if last + 2 < len(rows) else "live"
        cost = sum(s[-1] for s in h)
        out.append(f"path {i} {state} {last} {len(h)} {len(gaps[i])} {fmt(cost)}\n")
        sightings = {s[0]: s[1:] for s in h}
        for f in sorted([*sightings, *gaps[i]]):
            if f in sightings:
                k, x, y, c = sightings[f]
                out.append(f"at {f} {k} {x} {y} {fmt(c)}\n")
            else:
                out.append(f"gap {f}\n")
    return "".join(out)


def movies():
    yield 2, [[], [(2, 1, 0), (1, 3, 0)], [(7, 2, 0), (8, -1, 0)], []]
    yield 1, [[(1, 0, 0)], [], [(3, 1, 0)], [(4, 2, 0)], [], [], [(2, 0, 0)]]
    yield 0, [[(2, 0, 1)], [], [], [(2, 0, 1)], []]
    yield 2, [[], [], []]
    yield 2, [[(9, -2, 0), (1, 2, 0)], [(7, -1, 0), (3, 1, 0)],
              [(5, 0, 0), (2, 0, 0)], [(9, 1, 0), (1, -1, 0)]]
    yield 1, [[(i, 0, 0) for i in range(4)], [(9, 0, 0)], [], [(4, 1, 0)]]
    yield 2, [[(0, -1, 1)], [], [(8, 0, 0)], [(3, 1, 0)], [], [(3, 3, 0)]]
    yield 0, [[(0, i, i)] for i in range(32)]
    yield 2, [[(9, 0, 0), (1, 3, 3)], [(2, 0, 1)], [(8, 3, 2), (7, 0, 2)]]
    yield 0, [[(j, i, j) for j in reversed(range(6))] for i in range(4)]


def histories(mode):
    for r, rows in movies():
        yield encode(f"{mode} {r}", rows), follow(rows, r, mode)


def routed(mode):
    for i, (r, rows) in enumerate(movies()):
        if i in (6, 9):
            continue
        variant = "reverse" if i % 2 else "forward"
        count = 2 if i < 6 else 3
        yield encode(f"{mode} {r} {count} alternate {variant}", rows), follow(rows, r, "audit")
    # All four rows bid for the same two tags. Ranks 0 and 2 belong
    # to slot zero, but rank 1 must beat rank 2 in a globally tied plan.
    rows = [[(i, 0, 0) for i in range(4)], [(10, 0, 0), (-1, 0, 0)]]
    for order in ["reverse", "forward"]:
        yield encode(f"{mode} 0 2 alternate {order}", rows), follow(rows, 0, "audit")


def contention(mode):
    for r, rows in [
        (0, [[(j, 0, 0) for j in range(4)], [(8, 0, 0)], []]),
        (1, [[(4, 50, 0), (5, 1, 0)], [(2, 1, 1)], [(7, 52, 1), (3, 2, 2)]]),
        (0, [[], [(8, -1, 0)], [], [], [(9, -1, 0)]]),
    ]:
        yield encode(f"{mode} {r} 4 alternate reverse", rows), follow(rows, r, "audit")


def cancelled():
    yield from contention("retry")
    for rows in [
        [[(2, 1, 0), (1, 0, 0)], [(9, 1, 0), (4, 2, 0)], [], [(3, 3, 0)]],
        [[(5, 0, 0)], [], [(1, 0, 0)], [], []],
    ]:
        yield encode("retry 2 2 alternate forward", rows), follow(rows, 2, "audit")
