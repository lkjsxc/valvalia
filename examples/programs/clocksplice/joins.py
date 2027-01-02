"""Cartesian answers for small sessions, dense ties and wide tolerances."""
import random
from chunks import chunked, good
from points import LIMIT
from streams import event_rows, interleave


def cartesian(events, a, b, tolerance, limit, index=0):
    left, right = [[(t, n) for t, d, n, *_ in events if d == dev and t is not None] for dev in (a, b)]
    matches, seen, total = [], set(), 0
    for t, i in left:
        for u, j in right:
            if abs(t-u) <= tolerance:
                seen.update([i, j])
                if len(matches) <= limit:
                    matches.append((i, j))
                total += 1
    lost = [[i for _, i in side if i not in seen] for side in (left, right)]
    state = "truncated" if total > limit else "complete"
    rows = [f"j {index} {a} {b} {tolerance} {limit} {total} {min(total, limit)} "
            f"{len(lost[0])} {len(lost[1])} {state}"]
    rows += [f"match {i} {j}" for i, j in matches[:limit]]
    if total > limit:
        i, j = matches[limit]
        rows.append(f"cut {i} {j}")
    for dev, missing in zip((a, b), lost):
        rows += [f"miss {dev} {i}" for i in missing]
    return "\n".join(rows) + "\n"


def join_case(seed, dense=False):
    rng = random.Random(seed)
    a, b = rng.sample(range(32), 2)
    tol = rng.choice([0, 1, 2, 4, 7])
    limit = rng.choice([0, 1, 2, 6, 32, 1024])
    left, right = [sorted(rng.choices(range(-12, 13), k=rng.randint(0, 10))) for _ in (a,b)]
    if dense:
        left = right = [0] * 500
        tol, limit = 0, 3
    elif seed % 10 == 0:
        left, right = [], []
    elif seed % 10 == 1:
        left, right = [0, 0], [-tol-1, -tol, tol, tol+1]
    elif seed % 10 == 2:
        left = right = [0] * 7
    elif seed % 10 == 3:
        left, right, tol = [0], [4, 5, 5], 4
    streams = []
    for d, times in [(a,left), (b,right)]:
        streams.append([f"M {d} 0 -20", *((d, 0, t+20, t, 1) for t in times),
                        f"M {d} 40 20", (d, 0, 41, None, "after")])
    raw, events = interleave(rng, streams)
    data = ";".join([*raw, f"R {rng.randint(1, 16)}", f"J {a} {b} {tol} {limit}"]).encode()
    rows = event_rows(events, 0, True) + cartesian(events, a, b, tol, limit)
    return chunked(seed, data, rng), good(seed, data, rows)


def join_batches():
    for first in range(81000, 81200, 10):
        data, answers = zip(*(join_case(s) for s in range(first, first+10)))
        yield f"join-{first}-{first+9}", b"".join(data), 10, 0, b"".join(answers)
    data, answers = join_case(82000, True)
    yield "join-dense", data, 1, 0, answers
    commands = [f"M 2 0 {-LIMIT}", "E 2 0", f"M 1 0 {LIMIT}", "E 1 0",
                f"J 2 1 {2*LIMIT} 1", f"J 2 1 {2*LIMIT-1} 1"]
    events = [(-LIMIT,2,0,0,0,0,0), (LIMIT,1,1,0,0,0,0)]
    rows = (event_rows(events, 0, False) + cartesian(events, 2, 1, 2*LIMIT, 1)
            + cartesian(events, 2, 1, 2*LIMIT-1, 1, 1))
    yield "join-extreme", (";".join(commands)+"\n").encode(), 1, 0, rows.encode()
    yield ("join-refusals", b"J 1 1 0 1\nJ 0 1 8000000000000000001 0\nJ 0 1 0 1025\n"
           b"J 0 32 1 2\nJ 0 1 -1 0\nJ 0 1 2\n", 6, 2, b"error Range\n"*5 + b"error Syntax\n")
