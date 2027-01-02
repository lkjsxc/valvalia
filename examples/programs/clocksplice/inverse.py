"""Tick preimages checked by samples, including neighbors of wide answers."""
import random
from points import MAX, LIMIT, rounded


def value(marks, x):
    for a, b in zip(marks, marks[1:]):
        if a[0] <= x <= b[0]:
            return rounded(a, b, x)
    raise ValueError(x)


def inverse_answer(marks, start, end):
    lo, hi = marks[0][0], marks[-1][0]
    if hi - lo <= 128:
        matches = [x for x in range(lo, hi + 1) if start <= value(marks, x) <= end]
        if not matches:
            return "- empty"
        first, last = matches[0], matches[-1]
        if matches != list(range(first, last+1)):
            raise ValueError("non-contiguous preimage")
    else:
        def bound(tick):
            a, b = lo, hi + 1
            while a < b:
                mid = (a + b) // 2
                if value(marks, mid) < tick:
                    a = mid + 1
                else:
                    b = mid
            return a
        first, last = bound(start), bound(end + 1) - 1
        if first > last:
            return "- empty"
    for x in (first, last):
        assert start <= value(marks, x) <= end
    if first > lo:
        assert value(marks, first - 1) < start
    if last < hi:
        assert value(marks, last + 1) > end
    return f"{first} {last}"


def inverse_case(seed, marks, ranges):
    d = seed % 32
    records = [f"M {d} {x} {t}" for x, t in marks]
    expected = ["ok 0 0"]
    for i, (u, v) in enumerate(ranges):
        records.append(f"V {d} 0 {u} {v}")
        expected.append(f"v {i} {d} 0 {u} {v} {inverse_answer(marks, u, v)}")
    return ";".join(records) + "\n", "\n".join(expected) + "\n"


def inverse_batches():
    for first in range(51000, 51080, 10):
        cases = []
        for seed in range(first, first + 10):
            rng = random.Random(seed)
            a = rng.randrange(8)
            b = a + rng.randint(6, 20)
            c = b + rng.randint(1, 4)
            start = rng.randint(-19, 0)
            middle = start + rng.randint(1, 4)
            stop = middle + rng.randint(6, 15)
            marks = [(a, start), (b, middle), (c, stop)]
            ranges = [(t, t) for t in range(start - 1, stop + 2)]
            ranges += [(start - 1, stop + 1), (start + 1, middle), (middle - 1, middle + 1)]
            cases.append(inverse_case(seed, marks, ranges))
        data, answers = zip(*cases)
        yield (f"inverse-{first}-{first+9}", "".join(data).encode(), 10, 0,
               "".join(answers).encode())
    cases = [
        inverse_case(31, [(0, -LIMIT), (MAX, LIMIT)], [
            (-LIMIT, -LIMIT), (LIMIT, LIMIT), (-LIMIT, LIMIT), (-1, 1), (0, 0),
            (LIMIT-1030, LIMIT-1024), (-LIMIT+127, -LIMIT+255)]),
        inverse_case(1, [(MAX-2051, -LIMIT), (MAX-11, -LIMIT+1), (MAX, LIMIT)], [
            (-LIMIT, -LIMIT), (-LIMIT+1, -LIMIT+1), (0, 0), (LIMIT, LIMIT),
            (-LIMIT+1000, LIMIT-1000)]),
    ]
    data, answers = zip(*cases)
    yield "inverse-wide", "".join(data).encode(), 2, 0, "".join(answers).encode()
    yield ("inverse-gaps", b"M 2 5 8;E 0 5;V 2 0 8 8;V 2 0 9 9;V 0 0 5 6;V 2 1 8 8;V 2 0 9 8\n",
           1, 0, b"ok 0 1\n0 0 0 5 - unanchored\nv 0 2 0 8 8 5 5\nv 1 2 0 9 9 - empty\n"
           b"v 2 0 0 5 6 - unanchored\nv 3 2 1 8 8 - epoch\nv 4 2 0 9 8 - order\n")
    yield ("inverse-refusals", b"V 1 0 -4000000000000000001 0\nV 1 0 1 4000000000000000001\n"
           b"V 1 2 3\n", 3, 2, b"error Range\nerror Range\nerror Syntax\n")


def audit_ranges(data, output):
    """Check every tick query and both exterior neighbors from emitted rows."""
    lines = iter(output.decode("ascii").splitlines())
    domains = singletons = holes = plateaus = exterior = answers = 0
    for line in data.decode("ascii").splitlines():
        marks, ranges = [], []
        for record in line.split(";"):
            kind, device, *fields = record.split()
            if kind == "M":
                marks.append(tuple(map(int, fields)))
            else:
                epoch, low, high = map(int, fields)
                assert kind == "V" and epoch == 0
                ranges.append((low, high))
        assert next(lines) == "ok 0 0"
        first, last = marks[0][0], marks[-1][0]
        short = last - first <= 128
        if short:
            domains += 1
            ticks = {lo for lo, hi in ranges if lo == hi}
            if not set(range(marks[0][1]-1, marks[-1][1]+2)) <= ticks:
                raise AssertionError("missing tick")
        for i, (low, high) in enumerate(ranges):
            answers += 1
            parts = next(lines).split()
            assert parts[:6] == ["v", str(i), device, "0", str(low), str(high)]
            if low == high:
                singletons += 1
            if parts[6] == "-":
                assert parts[7] == "empty"
                if short:
                    assert not any(low <= value(marks, x) <= high for x in range(first, last+1))
                holes += 1
                continue
            x, y = map(int, parts[6:])
            assert first <= x <= y <= last
            assert low <= value(marks, x) <= value(marks, y) <= high
            if low == high and x < y:
                plateaus += 1
            if x > first:
                assert value(marks, x-1) < low
                exterior += 1
            if y < last:
                assert value(marks, y+1) > high
                exterior += 1
    assert next(lines, None) is None
    return dict(domains=domains, queries=answers, singletons=singletons,
                empty=holes, plateaus=plateaus, exterior_neighbors=exterior)
