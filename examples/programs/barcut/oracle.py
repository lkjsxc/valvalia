"""Independent stock equation. No simulation or planner-based pruning."""
from itertools import product


def jobs():
    for first, second, saw in product(range(2, 6), range(2, 6), (1, 2)):
        for n in range(4):
            for sizes in product(range(1, 5), repeat=n):
                yield {1: first, 2: second}, saw, sizes


def spec(bars, saw, sizes, start=0):
    fields = [saw, len(bars)]
    for bar, length in bars.items():
        fields.extend((bar, length))
    fields.append(len(sizes))
    for index, size in enumerate(sizes, start):
        fields.extend((f"p{index}", size))
    return " ".join(map(str, fields))


def solve(bars, saw, sizes):
    feasible = []
    for ids in product(bars, repeat=len(sizes)):
        cost = cuts = 0
        for bar in set(ids):
            count = ids.count(bar)
            used = sum(size for i, size in zip(ids, sizes) if i == bar)
            stock = bars[bar]
            if used + count * saw <= stock:
                cuts += count
            elif used + (count - 1) * saw == stock:
                cuts += count - 1
            else:
                break
            cost += stock
        else:
            feasible.append((cost, cuts, ids))
    return min(feasible, default=None)


def show(answer):
    if answer is None:
        return "none"
    cost, cuts, ids = answer
    return " ".join(map(str, ("best", cost, cuts, *ids)))


def matrix(mode):
    rows = [(f"{mode} {spec(*job)} 100", show(solve(*job))) for job in jobs()]
    assert len(rows) == 2720
    return rows


def mark(query, result, offsets=None, only=None):
    """Each unit must be handed out once, sawed once or saved once."""
    source = iter(query.split())
    next(source)
    saw, n = int(next(source)), int(next(source))
    bars = {int(next(source)): int(next(source)) for _ in range(n)}
    parts = [(next(source), int(next(source))) for _ in range(int(next(source)))]
    start = offsets or {i: 0 for i in bars}
    cells = {i: bytearray(size) for i, size in bars.items()}
    trace = iter(result.split())
    assert next(trace) == "list"

    def read():
        return tuple(int(next(trace)) for _ in range(3))

    def paint(span, color):
        i, a, b = span
        assert start[i] <= a < b <= start[i] + bars[i]
        for p in range(a - start[i], b - start[i]):
            assert cells[i][p] == 0
            cells[i][p] = color

    cuts = 0
    for index, (name, size) in enumerate(parts[:only]):
        assert next(trace) == "P" and next(trace) == name
        i, a, b = read()
        assert b - a == size
        paint((i, a, b), 10 + index)
        end = start[i] + bars[i]
        if b < end:
            assert next(trace) == "K"
            span = read()
            assert span == (i, b, b + saw)
            paint(span, 1)
            cuts += 1
            b += saw
        assert next(trace) == "R" and read() == (i, b, end)
    taken = 0
    for i, row in sorted(cells.items()):
        if not any(row):
            assert next(trace) == "U" and int(next(trace)) == i
            continue
        taken += len(row)
        if 0 in row:
            assert next(trace) == "T"
            span = read()
            assert span[0] == i
            paint(span, 2)
        assert all(row)
    assert next(trace) == "total" and read() == (taken, cuts, saw * cuts)
    assert list(trace) == []
