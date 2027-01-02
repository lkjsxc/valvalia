"""Drift controls use reduced fractions and translated copies of the clocks."""
from fractions import Fraction
from points import LIMIT, MAX, placement
from intervals import interval_answer


def flags_for(marks, p, q):
    rates = [Fraction(b - a, y - x) for (x, a), (y, b) in zip(marks, marks[1:])]
    return {i for i, (a, b) in enumerate(zip(rates, rates[1:]), 2) if abs(a - b) > Fraction(p, q)}


def quality_case(marks, p, q, translate, enabled=True):
    flags = flags_for(marks, p, q) if enabled else set()
    shifted = [(x, y + translate) for x, y in marks]
    if enabled and flags != flags_for(shifted, p, q):
        raise AssertionError("translation changed quality")
    rows = []
    expected = [f"ok 0 {len(marks)}"]
    for ordinal, (x, t) in enumerate(shifted):
        assert -LIMIT <= t <= LIMIT
        rows += [f"M 7 {x} {t}", f"E 7 {x}"]
        expected.append(f"7 {ordinal} 0 {x} {placement(shifted, x)}")
    if enabled:
        rows.append(f"D {p} {q}")
    for i, (x, _) in enumerate(shifted):
        a, b = max(0, x - 3), min(MAX + 1, x + 3)
        rows.append(f"I 7 0 {a} 0 {b}")
        expected += interval_answer(i, 7, 0, a, 0, b, shifted, flags)
    return ";".join(rows) + "\n", "\n".join(expected) + "\n"


def drift_batches():
    cases = []
    for direction in (-1, 1):
        for delta in (-1, 0, 1):
            # The new rate differs from 3 by exactly 1/2 at delta zero.
            marks = [(3, -48), (13, -18), (25, 18 + direction * 6 + delta)]
            assert bool(flags_for(marks, 1, 2)) == (direction * delta > 0)
            cases.append((marks, 1, 2))
    edge = LIMIT - 2 * 10**9
    half = MAX // 2
    cases += [
        ([(0, -edge), (half, -edge+1), (MAX, edge)], MAX-2, MAX),
        ([(0, -edge), (half, 0), (MAX, edge)], 1, MAX),
        ([(0, -edge), (half, 0), (MAX, edge)], 0, 1),
        ([(0, -edge), (1, edge-1), (MAX, edge)], MAX, MAX),
        ([(0, -edge), (half, 0), (2*half, edge)], 0, MAX),
        ([(MAX-29, -100), (MAX-19, -60), (MAX-9, -15), (MAX, -6)], 1, 2),
    ]
    # Equal sample widths make the slope difference exactly p/q. Both
    # cross-products exceed i128. Changing just one tick flips the strict test.
    for delta in (-1, 0, 1):
        marks = [(0, -35*10**17), (half, -15*10**17), (2*half, 25*10**17 + delta)]
        assert bool(flags_for(marks, 2*10**18, half)) == (delta > 0)
        cases.append((marks, 2*10**18, half))
    # Neighboring large products whose absolute difference is only one.
    k = (half-3)//2
    marks = [(0, -k-1), (2*k+1, 0), (4*k+4, k+2)]
    assert (k+1)*(2*k+3) - (k+2)*(2*k+1) == 1
    cases += [(marks, 0, MAX), (marks, 1, MAX)]
    for j, (marks, p, q) in enumerate(cases):
        twins = [quality_case(marks, p, q, 0, False)]
        twins.extend(quality_case(marks, p, q, t) for t in (0, 1000000007, -1000003))
        inputs, answers = zip(*twins)
        yield f"drift-{j}", "".join(inputs).encode(), len(twins), 0, "".join(answers).encode()
    yield ("drift-refused", b"D 1 0\nD 1 2;D 1 2\nD 9223372036854775808 1\n",
           3, 2, b"error Range\nerror Syntax\nerror Range\n")
    yield ("drift-reset", b"D 0 1;M 7 3 -6;M 7 4 -5;M 7 6 3;M 7 0 7;M 7 4 8;"
           b"I 7 0 3 0 6;I 7 1 0 1 4\n", 1, 0,
           b"ok 1 0\ni 0 7 0 3 0 6 2\npiece 3 4 -6 -5 1 good\npiece 4 6 -5 3 2 drift\n"
           b"i 1 7 1 0 1 4 1\npiece 0 4 7 8 1 good\n")


def audit_quality(output):
    """Compare every field across disabled, enabled and translated traces."""
    runs = []
    for line in output.decode("ascii").splitlines():
        if line.startswith("ok "):
            runs.append([])
        runs[-1].append(line.split())
    if len(runs) != 4:
        raise AssertionError("missing drift counterpart")
    raw, enabled, plus, minus = runs
    for a, b in zip(raw, enabled, strict=True):
        if b[0] == "piece":
            assert a[:-1] == b[:-1] and a[-1] == "good"
        elif a != b:
            raise AssertionError("quality changed a placement")
    for rows, delta in ((plus, 1000000007), (minus, -1000003)):
        for row, base in zip(rows, enabled, strict=True):
            if row[0] == "piece":
                for i in (3, 4):
                    row[i] = str(int(row[i]) - delta)
            elif row[0].isdigit():
                row[4] = str(int(row[4]) - delta)
            if row != base:
                raise AssertionError("translation changed flags or geometry")
    return {"raw_events": int(raw[0][2]), "translations": 2,
            "drift_pieces": sum(row[-1] == "drift" for row in enabled)}
