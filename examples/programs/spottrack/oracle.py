"""Exact extrapolation in physical units."""
from fractions import Fraction
from pathlib import Path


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


def sheets(n, active, options, picks, points, layout):
    workers, blocks, reverse = layout
    bits = {k: 1 << j for j, k in enumerate(sorted(points))}
    sequence = range(workers)
    for slot in reversed(sequence) if reverse else sequence:
        ranks = [j for j, i in enumerate(active)
                 if (i - 1) // (2 if blocks else 1) % workers == slot]
        local = [options[j] for j in ranks]
        chosen = tuple(picks[j] for j in ranks)
        best = {}
        for proposal in pairings(local):
            mask = sum(bits[entry[0]] for entry in proposal if entry)
            if mask not in best or score(proposal) < score(best[mask]):
                best[mask] = proposal
        yield f"sheet {n} {slot} {len(best)}\n"
        for mask, proposal in sorted(best.items()):
            label = "selected" if proposal == chosen else "option"
            yield f"{label} {mask} {fmt(score(proposal)[1])} {len(ranks)}\n"
            for rank, entry in zip(ranks, proposal):
                if entry is None:
                    yield f"skip {active[rank]}\n"
                else:
                    tag, cost = entry
                    yield f"take {active[rank]} {tag} {fmt(cost)}\n"


def follow(rows, radius, mode="paths", layout=None, decisions=None):
    paths = {}
    gaps = {}
    out = []
    for n, row in enumerate(rows):
        points = {tag: (x, y) for tag, x, y in row}
        active = [i for i, h in paths.items() if n - h[-1][0] <= 2]
        predictions = [position(paths[i], n) for i in active]
        options = [distances(p, row, radius) for p in predictions]
        picks = winner(options)
        if layout:
            out.extend(sheets(n, active, options, picks, points, layout))
        verbose = mode in ("audit", "shutdown")
        if verbose:
            out.append(f"frame {n}\n")
            for i, (x, y), opts in zip(active, predictions, options):
                out.append(f"predict {n} {i} {fmt(x)} {fmt(y)}\n" + allowed(i, opts))
        receipt = [str(n)]
        retired = 0
        for i, choice in zip(active, picks):
            if choice:
                k, c = choice
                if verbose:
                    out.append(f"match {i} {k} {fmt(c)}\n")
                receipt.append(f"t {i} {k} {fmt(c)}")
                paths[i].append((n, k, *points.pop(k), c))
            else:
                receipt.append(("x" if paths[i][-1][0]+2 == n else "m") + f" {i}")
                gaps[i].append(n)
                if verbose:
                    out.append(f"miss {i}\n")
                if paths[i][-1][0] + 2 == n:
                    retired += 1
                    if verbose:
                        out.append(f"close {i}\n")
        for k, pt in sorted(points.items()):
            i = len(paths) + 1
            receipt.append(f"b {i} {k}")
            paths[i] = [(n, k, *pt, 0)]
            gaps[i] = []
            if verbose:
                out.append(f"birth {i} {k}\n")
        if decisions is not None:
            decisions.append(" ".join(receipt))
        if mode in ("audit", "compact", "shutdown"):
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
    if mode == "shutdown":
        live = [(i,h[-1]) for i,h in paths.items() if len(rows) - h[-1][0] <= 2]
        out.append(f"live {len(live)}\n")
        for i, (n, k, x, y, _) in live:
            out.append(f"last {i} {n} {k} {x} {y} {len(rows)-n-1}\n")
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


def concurrent():
    from itertools import product
    # Equal cost with interleaved IDs, an unmatched birth, a gap,
    # a fractional velocity and a live exit in the same movie.
    rows = [[(9, 0, 0), (7, 0, 0), (6, 0, 0), (8, 0, 0)],
            [(4, 0, 0), (3, 0, 0), (2, 7, 1)],
            [(2, 0, 0), (3, 0, 0), (-1, 1, 0)], [(8, 1, 0), (9, 0, 0)]]
    expected = follow(rows, 2, "audit")
    yield encode("audit 2", rows), expected
    for count, layout, order in product(range(1, 5), ("alternate", "blocks"), ("forward", "reverse")):
        yield encode(f"parallel 2 {count} {layout} {order}", rows), expected
    for i in (0, 1, 3, 4, 6):
        r, movie = list(movies())[i]
        yield encode(f"shutdown {r} 2 blocks reverse", movie), follow(movie, r, "shutdown")
    yield from contention("parallel")


def offers():
    # Confirm all exact local subsets against independent enumeration,
    # including dominated subsets, equal costs, an idle slot, and a gap.
    for count, blocks, reverse, r, rows in [
        (2, False, True, 3, [[(1, 1, 0), (2, 3, 0), (3, -1, 0)],
                             [(7, 2, 0), (8, -1, 0)]]),
        (2, True, False, 0, [[(j, 0, 1) for j in range(4)],
                             [(5, 0, 1), (-9, 0, 1)], []]),
        (3, False, True, 2, [[(9, 0, 1)], [], [(3, 1, 0)], [(7, 2, 0)]]),
        (1, False, False, 9, [[(1, 3, 0), (2, 2, 0), (3, 1, 0)],
                              [(5, 1, 0), (-1, 2, 0), (-3, 3, 0)]]),
    ]:
        layout = "blocks" if blocks else "alternate"
        order = "reverse" if reverse else "forward"
        line = encode(f"offers {r} {count} {layout} {order}", rows)
        yield line, follow(rows, r, "audit", (count, blocks, reverse))


def losing_offers():
    # Slot 1 wins the only tag globally, regardless of the choice in
    # slot 0. Slot 0 should prefer ID 1 by cost, by tie, then ID 3 by cost.
    for x in (3, 2, 1):
        rows = [[(1, 0, 0), (2, 1, 0), (3, x, 0)], [(8, 1, 0)]]
        yield encode("offers 3 2 alternate reverse", rows), follow(rows, 3, "audit", (2, False, True))


def journals():
    for index in (1, 3, 4):
        radius, rows = list(movies())[index]
        receipt = []
        expected = follow(rows, radius, "audit", decisions=receipt)
        source = encode(f"journal {radius} 2 blocks reverse", rows)
        head = encode(f"verify {radius} 2 blocks reverse", [sorted(row) for row in rows])
        review = head + "@" + "|".join(receipt)
        yield source, review + "\n" + expected
        yield review.replace("2 blocks reverse", "3 alternate forward"), expected

    rows = [[(1, 1, 0), (2, 3, 0)], [(7, 2, 0), (8, -1, 0)], [], []]
    head = encode("verify 2 2 alternate forward", rows)
    correct = "0 b 1 1 b 2 2|1 t 1 8 4/1 t 2 7 1/1|2 m 1 m 2|3 x 1 x 2"
    yield head + "@" + correct, follow(rows, 2, "audit")
    yield head, "error 0 1 log_missing\n"
    yield head.replace("verify", "parallel") + "@" + correct, "error 0 1 log_header\n"
    for old, new, issue in [
        ("0 b", "1 b", "1 1 log_frame"),
        ("t 2 7", "t 1 7", "2 7 log_id"),
        ("t 2 7", "t 2 8", "2 8 log_tag"),
        ("4/1", "8/2", "2 5 log_cost"),
        ("4/1", "0/1", "2 5 log_cost"),
        ("3 x 1", "3 m 1", "4 2 log_change"),
        ("2 m 1 m 2", "2 m 1 m 2 m 3", "3 6 log_extra"),
        ("|3 x 1 x 2", "", "4 1 log_short"),
        ("|3 x 1 x 2", "|3 x 1 x 2|4", "5 1 log_long"),
    ]:
        yield head + "@" + correct.replace(old, new), f"error {issue}\n"


def parallel_file():
    # Exercise the README examples as stdin, including the complete
    # reusable line emitted before the fourth audit.
    rewrite = None
    for line in (Path(__file__).parent / "parallel.txt").read_text().splitlines():
        header, *frames = line.split("@", 1)[0].split("|")
        mode, radius, workers, layout, order = header.split()
        rows = []
        for n, frame in enumerate(frames):
            index, *items = map(int, frame.split())
            assert index == n
            it = iter(items)
            rows.append(list(zip(it, it, it, strict=True)))
        groups = None
        if mode == "offers":
            groups = int(workers), layout == "blocks", order == "reverse"
        receipts = []
        report = follow(rows, int(radius), "shutdown" if mode == "shutdown" else "audit",
                        groups, receipts)
        if mode == "journal":
            review = header.replace("journal", "verify")
            rewrite = encode(review, [sorted(row) for row in rows]) + "@" + "|".join(receipts)
            report = rewrite + "\n" + report
        if mode == "verify":
            assert line == rewrite.replace("2 blocks reverse", "3 alternate forward")
        yield line, report
