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
