"""Exact rational controls for the index, independent of either program."""
from fractions import Fraction
import random

MAX = 2**63 - 1
LIMIT = 4 * 10**18


def rounded(a, b, x):
    (left, start), (right, end) = a, b
    if not left <= x <= right or left == right:
        raise ValueError("invalid segment")
    return (start + Fraction((end - start) * (x - left), right - left) + Fraction(1, 2)) // 1


def placement(marks, x):
    if not marks:
        return "- unanchored"
    if x < marks[0][0]:
        return "- before"
    if x > marks[-1][0]:
        return "- after"
    if len(marks) == 1:
        return f"{marks[0][1]} 0"
    for segment, (a, b) in enumerate(zip(marks, marks[1:]), 1):
        if x <= b[0]:
            return f"{rounded(a, b, x)} {segment}"
    raise AssertionError("missing segment")


def point_case(seed):
    rng = random.Random(seed)
    device, lone, blank, wide, unused = rng.sample(range(32), 5)
    n = rng.randint(18, 37)
    xs = sorted(rng.sample(range(10, 16000), n))
    ts = sorted(rng.sample(range(-20000, 20000), n))
    index = {
        (device, 0): list(zip(xs, ts)),
        (device, 1): [(0, 20000), (6, 20003), (10, 20004)],
        (lone, 0): [(7, -6)],
        (blank, 0): [],
        (wide, 0): [(0, -LIMIT), (MAX, LIMIT)],
    }
    records = []
    for (d, _), marks in index.items():
        for x, t in marks:
            record = f"M {d} {x} {t}"
            records.append(record)
            if rng.randrange(3) == 0 or x == 7:
                records.append(record)
    records.append(f"E {blank} 42")
    queries = [(device, 0, x) for x in xs]
    queries += [(device, 1, x) for x in range(12)]
    queries += [(lone, 0, x) for x in (6, 7, 8)]
    queries += [(wide, 0, x) for x in (0, MAX // 2, MAX // 2 + 1, MAX - 1, MAX)]
    queries += [(blank, 0, 42), (unused, 0, 0), (device, 2, 0),
                (device, 0, 0), (device, 0, MAX)]
    while len(queries) < 100:
        queries.append((device, 0, rng.randint(0, xs[-1])))
    rng.shuffle(queries)
    expected = ["ok 1 1", f"{blank} 0 0 42 - unanchored"]
    for i, (d, epoch, x) in enumerate(queries):
        records.append(f"P {d} {epoch} {x}")
        m = index.get((d, epoch))
        result = "- epoch" if m is None else placement(m, x)
        expected.append(f"p {i} {d} {epoch} {x} {result}")
    return ";".join(records) + "\n", "\n".join(expected) + "\n"


def point_batches():
    for first in range(21000, 21020, 5):
        data, answers = zip(*(point_case(s) for s in range(first, first + 5)))
        yield (f"points-{first}-{first+4}", "".join(data).encode(), 5, 0, "".join(answers).encode())


def original_rows(line):
    """Reconstruct successful round-five traces in input order, then sort."""
    previous, epoch, anchors, events = {}, {}, {}, []
    for record in line.split(";"):
        kind, number, sample, *tail = record.split()
        d, x = int(number), int(sample)
        epoch[d] = epoch.get(d, 0) + int(x < previous.get(d, 0))
        previous[d] = x
        key = (d, epoch[d])
        marks = anchors.setdefault(key, {})
        if kind == "M":
            tick = int(tail[0])
            if marks.setdefault(x, tick) != tick:
                raise ValueError("conflicting generated marker")
        else:
            events.append((d, epoch[d], x))
    rows = []
    for n, (d, e, x) in enumerate(events):
        result = placement(list(anchors[d, e].items()), x)
        order = MAX if result.startswith("- ") else int(result.split()[0])
        rows.append((order, d, n, f"{d} {n} {e} {x} {result}"))
    return [f"ok {sum(epoch.values())} {len(events)}", *(r[3] for r in sorted(rows))]


def original_answers(data):
    return "".join(row + "\n" for line in data.decode().splitlines()
                   for row in original_rows(line)).encode()


def index_limits():
    # Place queries before and between acquisitions. They cannot start epochs.
    marks = [(i * 7, i * 3 - 1000) for i in range(1019)]
    probes = [marks[-1][0], 0, marks[527][0], 1, MAX]
    raw = [f"M 3 {x} {t}" for x, t in marks]
    answers = ["ok 0 0"]
    for i, x in enumerate(probes):
        raw.insert(i*249, f"P 3 0 {x}")
        answers.append(f"p {i} 3 0 {x} {placement(marks, x)}")
    yield "index-limit", (";".join(raw)+"\n").encode(), 1, 0, ("\n".join(answers)+"\n").encode()
    yield ("point-refusals", b"P 1 2\nP 32 0 0\nP 1 -1 2\nP 1 0 9223372036854775808\n"
           b"P 1 2 3 4\nP 0 0 0;M 0 0 4;M 0 0 5\n", 6, 2,
           b"error Syntax\nerror Range\nerror Range\nerror Range\nerror Syntax\nerror Conflict\n")
