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


def layout(bars, saw, sizes, ids, offset, first):
    low = offset.copy()
    terms = ["list"]
    cuts = 0
    for k, (size, i) in enumerate(zip(sizes, ids, strict=True), first):
        end = offset[i] + bars[i]
        terms.extend(("P", f"p{k}", i, low[i], low[i] + size))
        low[i] += size
        if low[i] < end:
            terms.extend(("K", i, low[i], low[i] + saw))
            low[i] += saw
            cuts += 1
        terms.extend(("R", i, low[i], end))
    left = {}
    for i in sorted(bars):
        end = offset[i] + bars[i]
        if i not in ids:
            terms.extend(("U", i))
        elif low[i] < end:
            terms.extend(("T", i, low[i], end))
        if low[i] < end:
            left[i] = end - low[i]
    terms.extend(("total", sum(bars[i] for i in set(ids)), cuts, cuts * saw))
    return " ".join(map(str, terms)), low, left


def stops(bars, saw, sizes):
    best = solve(bars, saw, sizes)
    if best is None:
        return
    for k in range(len(sizes) + 1):
        q = f"stop {spec(bars, saw, sizes)} 10000 {k}"
        before, low, left = layout(bars, saw, sizes[:k], best[2][:k],
                                   dict.fromkeys(bars, 0), 0)
        suffix = solve(left, saw, sizes[k:])
        due = "due" + "".join(f" p{i} {sizes[i]}" for i in range(k, len(sizes)))
        after, _, _ = layout(left, saw, sizes[k:], suffix[2], low, k)
        yield q, f"{before} | {due} | {after}"


def prefixes(full):
    sample = [({1: 11, 2: 8}, 1, (5, 8, 5)), ({7: 6, 8: 6}, 2, (3, 3, 1)),
              ({3: 13, 6: 11, 8: 9}, 1, (6, 5, 4, 6, 5, 4)),
              ({2: 5, 1: 5}, 1, (2, 2, 2)), ({3: 7}, 2, (5,)), ({1: 2}, 1, ())]
    rows = [row for job in sample for row in stops(*job)]
    if full:
        extra = [row for job in jobs() for row in stops(*job)]
        assert len(extra) == 2768
        rows += extra
    return rows


def mark_stop(query, result):
    fields = query.split()
    saw, n = map(int, fields[1:3])
    bars = dict(zip(map(int, fields[3:3+2*n:2]), map(int, fields[4:3+2*n:2])))
    first = 3 + 2 * n
    last = first + 1 + 2 * int(fields[first])
    due = fields[first + 1:last]
    counts = fields[-1:] if fields[0] == "stop" else fields[last+4::5]
    offsets = dict.fromkeys(bars, 0)
    reports = iter(result.split(" | "))
    for field in [*counts, None]:
        count = int(field) if field is not None else len(due) // 2
        text = next(reports)
        if text.startswith(("pending ", "refuse ", "limit")):
            break
        job = f"plan {spec(bars, saw, ())[:-1]}{len(due)//2} " + " ".join(due)
        mark(job, text, offsets, count)
        if field is None:
            break
        due = due[2 * count:]
        assert next(reports).split() == ["due", *due]
        tokens = iter(text.split()[1:])
        remaining = {}
        for tag in tokens:
            if tag == "total":
                break
            if tag == "U":
                i = int(next(tokens))
                remaining[i] = bars[i]
                continue
            if tag == "P":
                next(tokens)
            i, low, high = (int(next(tokens)) for _ in range(3))
            if tag == "T":
                offsets[i], remaining[i] = low, high - low
        bars = remaining
    assert list(reports) == []
