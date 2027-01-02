"""Isolated and paired validator faults with independently known locations."""
from itertools import combinations
from math import isqrt
from random import Random

from cases import OPEN, SOLVED
from catalog import cases, encode
from routes import batches, changed_answer, compare, measure, require, run
from work import replay

RULES = ("shape", "partition", "given", "row", "column", "box", "repeat", "sum")


def completions(n):
    side = isqrt(n)
    seen = set()
    for seed in range(91000, 92000):
        rng = Random(seed)

        def axis():
            return [band * side + k for band in rng.sample(range(side), side)
                    for k in rng.sample(range(side), side)]

        alphabet = rng.sample(range(1, n + 1), n)
        rows, cols = axis(), axis()
        grid = tuple(alphabet[(r * side + r // side + c) % n] for r in rows for c in cols)
        if grid not in seen:
            yield seed, grid
            seen.add(grid)
            if len(seen) == 20:
                return
    raise AssertionError("insufficient distinct grids")


def conflicts(grid, n):
    side = isqrt(n)
    seen = set()
    failures = {}
    for i, d in enumerate(grid):
        r, c = divmod(i, n)
        for kind, group in zip(RULES[3:6], (r, c, (r // side) * side + c // side)):
            key = (kind, group, d)
            if key in seen:
                failures.setdefault(kind, i)
            seen.add(key)
    return failures


def damage(grid, n, rules):
    # Swap two rows across bands for a pure box error. A vertical or horizontal
    # swap inside one box preserves that box and one of the two line families.
    side = isqrt(n)
    g = list(grid)
    if "box" in rules:
        k = side * n
        g[:n], g[k:k+n] = g[k:k+n], g[:n]
    if "row" in rules:
        g[0], g[n] = g[n], g[0]
    if "column" in rules:
        g[-1], g[-2] = g[-2], g[-1]
    expected = conflicts(g, n)
    require(expected.keys() == set(rules).intersection(RULES[3:6]), (rules, g, expected))
    return g, expected


def mutation(n, seed, grid, rules):
    g, expected = damage(grid, n, rules)
    length = n * n
    clues = ["."] * length
    if "given" in rules:
        k = seed % length
        clues[k] = str(g[k] % n + 1)
        expected["given"] = k

    cells = [[i] for i in range(length)]
    if "repeat" in rules:
        first = seed % n
        other = next(i for i in range(n, length) if g[i] == g[first])
        cells[first].append(other)
        del cells[other]
        expected["repeat"] = other
    if "partition" in rules:
        # Append a duplicate. Earlier cages, including any repeat, stay intact.
        k = (seed + 7) % length
        cells.append([k])
        expected["partition"] = k

    cages = []
    for j, members in enumerate(cells):
        total = sum(g[i] for i in members)
        if "sum" in rules and j == n:
            total = total % (n * (n + 1) // 2) + 1
            expected["sum"] = j
        cages.append(f"{total}:" + ",".join(map(str, members)))
    if "shape" in rules:
        # Extra cell outside the completed board. The first n*n cells and
        # every other mutation remain in place.
        g.append(1)
        expected["shape"] = length
    case = f"{n} 100 {''.join(clues)} " + " ".join(cages)
    answer = "".join(map(str, g))
    require(set(expected) == set(rules), (rules, expected))
    verdict = next((f"{key} {expected[key]}" for key in RULES if key in expected), "ok")
    return "V\t" + case + "\t" + answer, verdict


def fixtures():
    seeds = []
    tests = []
    for n in (4, 9):
        for seed, grid in completions(n):
            seeds.append((n, seed))
            for size in (0, 1, 2):
                for rules in combinations(RULES, size):
                    tests.append(mutation(n, seed, grid, rules))
    require(len(set(tests)) == len(tests) == 1480 and len(seeds) == 40, "mutation coverage")
    return seeds, tests


def edges():
    return [
        ("V\t", "shape 0"),
        (f"V\t{OPEN}\t", "shape 0"),
        (f"V\t{OPEN}\t{SOLVED[:-1]}", "shape 15"),
        (f"V\t{OPEN}\t{SOLVED[:7]}.{SOLVED[8:]}", "shape 7"),
        (f"V\t{OPEN}\t{SOLVED[:6]}5{SOLVED[7:]}", "shape 6"),
        (f"V\t{OPEN.replace('....', '..5.', 1)}\t{SOLVED}", "shape 2"),
        (f"V\t{OPEN.replace('2,3', '2,16', 1)}\t{SOLVED}", "partition 16"),
        (f"V\t{OPEN.replace('0,1', '1', 1)}\t{SOLVED}", "partition 0"),
        (f"V\t{OPEN.replace('2,3 10:4,', '2,3,4 10:')}\t{SOLVED}", "partition 4"),
        (f"V\t{OPEN.replace('10:0', '11:0')}\t{SOLVED}", "shape 0"),
        (f"V\t{OPEN.replace('10:0', '0:0')}\t{SOLVED}", "shape 0"),
        (f"V\t{OPEN.replace('0,1', '0,,1')}\t{SOLVED}", "shape 0"),
        (f"V\t{OPEN}\t{SOLVED}", "ok"),
    ]


def old_witnesses(commands):
    reports = []
    for records, count in cases().values():
        valid = records[:count]
        rust = run(commands["rust"], encode(valid))[0].decode().splitlines()
        require(len(rust) == count, "old Rust result count")
        for case, result in zip(valid, rust):
            for grid in replay(case).split()[2:] + result.split()[1:]:
                reports.append((f"V\t{case}\t{grid}", "ok"))
    require(len(reports) == 177, "witness count")
    return reports


def check(commands):
    seeds, tests = fixtures()
    print("validator seeds", seeds)
    tests.extend(edges())
    tests.extend(old_witnesses(commands))
    records, expected = zip(*tests)
    require(len(tests) == 1670, "validator population")
    outputs = batches(commands, encode(records), rows=64)
    for name, out in outputs.items():
        compare(name, encode(expected), out)
    changed_answer(outputs["native"], b"shape 0\n" + outputs["native"].split(b"\n", 1)[1])
    subset = [0, 1, 10, 740, 748, 760, -1]
    sample = encode(records[i] for i in subset)
    answers = encode(expected[i] for i in subset)
    measure(commands, sample, dict.fromkeys(commands, answers))
    print("validation complete expected=1670 completed=1670 boards=40 faults=1440 edges=13 witnesses=177")
