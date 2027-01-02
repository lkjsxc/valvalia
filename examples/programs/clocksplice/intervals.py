"""A discrete coverage witness. Assign each source unit, then coalesce."""
import random
from points import MAX, LIMIT, rounded


def owner(marks, x):
    if not marks:
        return "unanchored"
    if len(marks) == 1:
        return "isolated"
    if x < marks[0][0]:
        return "before"
    for i in range(1, len(marks)):
        if x < marks[i][0]:
            return i
    return "after"


def partition(marks, lo, hi, flags=()):
    spans = []
    for x in range(lo, hi):
        key = owner(marks, x)
        if spans and spans[-1][2] == key:
            spans[-1][1] = x + 1
        else:
            spans.append([x, x + 1, key])
    if [x for a, b, _ in spans for x in range(a, b)] != list(range(lo, hi)):
        raise AssertionError("a source unit was lost or repeated")
    rows = []
    for x, y, seg in spans:
        if isinstance(seg, str):
            rows.append(f"gap {x} {y} {seg}")
        else:
            a, b = marks[seg - 1], marks[seg]
            start, end = rounded(a, b, x), rounded(a, b, y)
            quality = "drift" if seg in flags else "good"
            rows.append(f"piece {x} {y} {start} {end} {seg} {quality}")
    return rows


def interval_answer(index, d, epoch, x, stop_epoch, y, marks, flags=()):
    header = f"i {index} {d} {epoch} {x} {stop_epoch} {y}"
    if epoch != stop_epoch:
        return [header + " - reset"]
    if x > y:
        return [header + " - order"]
    if marks is None:
        return [header + " - epoch"]
    pieces = partition(marks, x, y, flags)
    return [header + f" {len(pieces)}", *pieces]


def interval_batches():
    markers = {
        (0, 0): [(3, -5), (9, -2), (17, 2), (25, 14)],
        (0, 1): [(1, 18), (3, 21)],
        (1, 0): [(5, 120)],
        (2, 0): [],
        (3, 0): [(0, -LIMIT), (MAX, LIMIT)],
    }
    events = [f"M {d} {x} {t}" for (d, epoch), m in markers.items() for x, t in m]
    events.append("E 2 7")
    queries = [(0, 0, x, 0, y) for x, y in (
        (3, 9), (9, 17), (17, 25), (3, 25), (4, 16), (8, 18), (2, 26),
        (0, 3), (0, 4), (22, 30), (25, 31), (9, 9), (4, 8), (14, 16))]
    queries += [(1, 0, 0, 0, 12), (2, 0, 0, 0, 8), (0, 1, 0, 1, 5),
                (0, 0, 15, 1, 2), (0, 2, 1, 2, 7), (0, 0, 11, 0, 6),
                (3, 0, MAX-13, 0, MAX+1), (3, 0, 0, 0, 23),
                (3, 0, MAX//2, 0, MAX//2+9)]
    rng = random.Random(41000)
    while len(queries) < 120:
        a, b = sorted(rng.sample(range(33), 2))
        queries.append((0, 0, a, 0, b))
    assert rounded(markers[0, 0][0], markers[0, 0][1], 4) == -4
    assert rounded(markers[0, 0][1], markers[0, 0][2], 14) == 1
    for first in range(0, 120, 30):
        records = events.copy()
        answers = ["ok 1 1", "2 0 0 7 - unanchored"]
        for i, q in enumerate(queries[first:first+30]):
            records.append("I " + " ".join(map(str, q)))
            answers += interval_answer(i, *q, markers.get(q[:2]))
        yield (f"intervals-41000-{first}", (";".join(records)+"\n").encode(), 1, 0,
               ("\n".join(answers)+"\n").encode())
    yield ("interval-limits", b"I 1 0 9223372036854775809 0 9\nI 1 0 7 0 9223372036854775809\n"
           b"I 32 0 1 0 2\nI 0 0 1 2\n", 4, 2, b"error Range\n"*3 + b"error Syntax\n")


def coverage(output):
    """Check contiguity and ownership on emitted rows without marker data."""
    requests = pieces = gaps = samples = rejected = 0
    remaining = 0
    cursor = end = 0
    for raw in output.splitlines():
        fields = raw.split()
        if fields[0] == b"i":
            if remaining:
                raise AssertionError("missing partition tail")
            requests += 1
            if fields[7] == b"-":
                rejected += 1
                continue
            cursor, end, remaining = (int(fields[i]) for i in (4, 6, 7))
            if (cursor == end) != (remaining == 0):
                raise AssertionError("empty interval mismatch")
        elif fields[0] in (b"gap", b"piece"):
            left, right = map(int, fields[1:3])
            if not remaining or cursor != left or not left < right <= end:
                raise AssertionError("lost or repeated source samples")
            if fields[0] == b"piece":
                pieces += 1
                if int(fields[3]) > int(fields[4]):
                    raise AssertionError("time moved backwards")
            else:
                gaps += 1
            samples += right - left
            cursor = right
            remaining -= 1
            if not remaining and cursor != end:
                raise AssertionError("incomplete partition")
    if remaining:
        raise AssertionError("truncated interval output")
    return {"intervals": requests, "pieces": pieces, "gaps": gaps,
            "covered_and_gap_samples": samples, "rejected": rejected}
