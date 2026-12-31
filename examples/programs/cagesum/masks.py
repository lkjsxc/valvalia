"""Cross-check residual combinations and every restored mask against a fresh grid."""
from functools import lru_cache
from math import isqrt
from random import Random

from cases import OPEN, SOLVED
from catalog import encode
from routes import batches, changed_answer, compare, measure, require

SEEDS = range(94000, 94100)


@lru_cache(None)
def subsets(available):
    # Walk submasks directly, including the empty residual assignment.
    groups = {}
    bits = available
    while True:
        total = sum(i + 1 for i in range(9) if bits >> i & 1)
        groups.setdefault((bits.bit_count(), total), []).append(bits)
        if not bits:
            break
        bits = (bits - 1) & available
    return groups


def union(values):
    result = 0
    for x in values:
        result |= x
    return result


def table(n, available):
    rows = []
    for (count, total), values in sorted(subsets(available).items()):
        members = ",".join(map(str, reversed(values)))
        rows.append(f"{count}/{total}/{union(values)}={members}")
    return f"C\t{n}\t{available}", " ".join(rows)


def sample(n, seed):
    rng = Random(seed)
    side = isqrt(n)

    def shuffle(count):
        return rng.sample(range(count), count)

    def axis():
        return [outer * side + inner for outer in shuffle(side) for inner in shuffle(side)]

    rows, cols = axis(), axis()
    alphabet = rng.sample(range(1, n + 1), n)
    solution = [alphabet[(r * side + r // side + c) % n] for r in rows for c in cols]
    cages = []
    for j in shuffle(n):
        line = [n * j + i if seed % 2 else n * i + j for i in shuffle(n)]
        while line:
            take = rng.randint(1, len(line))
            cells, line = line[:take], line[take:]
            cages.append((sum(solution[i] for i in cells), cells))
    order = shuffle(n * n)
    return cages, solution, order


def audit(n, seed):
    cages, solution, order = sample(n, seed)
    parts = [f"{total}:" + ",".join(map(str, cells)) for total, cells in cages]
    puzzle = f"{n} 0 " + "." * (n * n) + " " + " ".join(parts)
    answer = "".join(map(str, solution))
    record = f"U\t{puzzle}\t{answer}\t" + ",".join(map(str, order))
    grid = [0] * len(order)
    states = []
    full = (1 << n) - 1
    side = isqrt(n)

    def used(indices):
        return union(1 << (grid[j] - 1) for j in indices if grid[j])

    for i in order:
        r, c = divmod(i, n)
        row = used(range(r * n, r * n + n))
        column = used(range(c, n * n, n))
        top = (r - r % side) * n + c - c % side
        square = used(top + k * n + j for k in range(side) for j in range(side))
        total, members = next(cage for cage in cages if i in cage[1])
        free = full ^ used(members)
        left = sum(grid[j] == 0 for j in members)
        target = total - sum(grid[j] for j in members)
        support = union(subsets(free)[left, target])
        mask = support & ~(row | column | square)
        require(mask >> (solution[i] - 1) & 1, (n, seed, i, mask))
        fields = i, row, column, square, free, left, target, support, mask
        states.append("/".join(map(str, fields)))
        grid[i] = solution[i]
    return record, f"undo {len(states)} " + " ".join(reversed(states))


def edges():
    order = ",".join(map(str, range(16)))
    prefix = f"U\t{OPEN}\t{SOLVED}\t"
    return [(x, "error") for x in (
        "C\t5\t0", "C\t9\t512", "C\t4\t16", "C\t4\t-1", "C\t4\t1\t",
        prefix, prefix + order[:-3], prefix + order + ",", prefix + order + ",0",
        prefix + order.replace("1,", "0,", 1), prefix + order[:-2] + "16",
        prefix.replace(SOLVED, SOLVED[::-1][:-1] + "5") + order,
        prefix.replace(SOLVED, "2" + SOLVED[1:]) + order,
        prefix.replace(".", "1", 1) + order,
    )]


def controls():
    return [table(4, 0), table(4, 15), table(9, 429),
            audit(4, SEEDS[0]), audit(9, SEEDS[-1]), edges()[9]]


def check(commands):
    tests = [table(n, available) for n in (4, 9) for available in range(1 << n)]
    count = sum(len(members) for n in (4, 9) for available in range(1 << n)
                for members in subsets(available).values())
    require(len(tests) == 528 and count == 19764, "set coverage")
    print("undo seeds 4x4 94000..94049 9x9 94050..94099")
    tests.extend(audit(4 if seed < 94050 else 9, seed) for seed in SEEDS)
    tests.extend(edges())
    require(len(tests) == 642, "mask population")
    inputs, expected = zip(*tests)
    outputs = batches(commands, encode(inputs), rows=64)
    for name, out in outputs.items():
        compare(name, encode(expected), out)
    changed_answer(outputs["native"], outputs["native"].replace(b"0/0/0=0", b"0/0/1=0", 1))
    sample_in, sample_out = zip(*controls())
    measure(commands, encode(sample_in), dict.fromkeys(commands, encode(sample_out)))
    print("masks complete expected=642 completed=642 keys=528 sets=19764 seeds=100 undo=4850 edges=14")
