"""Replay the numeric stream, geometry and traversal order of each source."""
from hashlib import sha256
from math import isqrt

from cases import SOLVED
from catalog import encode
from routes import batches, changed_answer, compare, measure, require, run

SMALL = (0, 999999999, *range(96001, 96099))
LARGE = tuple(range(96101, 96133))
DIGEST = "5d5692aeeb0d23e5694e2453659a94667d881da98c6a86a462ba9cb626c6747b"


def command(n, seed, limit=512):
    return f"G\t{n}\t{seed}\t{limit}"


def source(n, seed, limit=512):
    state = seed + 1

    def draw(k):
        nonlocal state
        state = 48271 * state % 2147483647
        return state % k

    def permute(length):
        values = list(range(length))
        for k in range(length, 1, -1):
            i = draw(k)
            values[i], values[k-1] = values[k-1], values[i]
        return values

    side = isqrt(n)

    def axis():
        return [block * side + j for block in permute(side) for j in permute(side)]

    rows, cols, digits = axis(), axis(), permute(n)
    values = [digits[(r * side + r // side + c) % n] + 1 for r in rows for c in cols]
    unowned = set(range(n * n))
    cages = []
    while unowned:
        members = [min(unowned)]
        unowned.remove(members[0])
        count = (1, 2, 2, 2, 3, 4)[draw(6)]
        while len(members) < count:
            used = {values[i] for i in members}
            candidates = sorted(j for j in unowned if values[j] not in used and any(
                abs(i // n - j // n) + abs(i % n - j % n) == 1 for i in members))
            if not candidates:
                break
            members.append(candidates[draw(len(candidates))])
            unowned.remove(members[-1])
        total = sum(values[i] for i in members)
        cages.append(f"{total}:" + ",".join(map(str, members)))
    puzzle = f"{n} {limit} " + "".join(map(str, values)) + " " + " ".join(cages)
    order = ",".join(map(str, permute(n * n)))
    return f"S1|{seed}|{puzzle}|{order}"


def unpack(text):
    version, seed, puzzle, order = text.split("|")
    require(version == "S1", "source format")
    width, limit, grid, cages = puzzle.split(" ", 3)
    return int(width), int(seed), int(limit), grid, cages, list(map(int, order.split(",")))


def geometry_controls():
    # Check geometry independently of the random sequence. Place the
    # specified cage first, then cover the remaining cells with singletons.
    def board(grid, members):
        n = isqrt(len(grid))
        total = sum(int(grid[i]) for i in members)
        first = str(total) + ":" + ",".join(map(str, members))
        rest = " ".join(f"{d}:{i}" for i, d in enumerate(grid) if i not in members)
        order = ",".join(map(str, range(n * n)))
        return f"S1|1|{n} 7 {grid} {first} {rest}|{order}"

    full = board(SOLVED, [0])
    large = unpack(source(9, 1))[3]
    valid = [full, board(SOLVED, [0, 1, 2, 3]), board(large, range(4))]
    invalid = [
        board(large, range(5)),           # Connected and correct, but too large.
        board(SOLVED, [0, 10]),          # Disconnected.
        board(SOLVED, [3, 4]),           # Consecutive indices across a row boundary.
        board(SOLVED, [0, 1, 5, 6]),     # Connected with two ones and the right sum.
        full.replace("1:0 ", "1:0 1:0 "),
        full.replace("1:0 ", ""),
        full.replace("1:0 ", "2:0 "),
        board("2" + SOLVED[1:], [0]),    # All cage sums match an invalid solution.
        full.replace(SOLVED, "." * 16),
        full.replace("|0,1,", "|1,1,"),
        full + ",0",
    ]
    require(len(set(valid + invalid)) == len(valid) + len(invalid), "duplicate control")
    return valid, invalid


def edges():
    return [(record, "error") for record in (
        "G\t", "G\t4\t1", "G\t5\t1\t1", "G\t9\t-1\t3", "G\t4\t1000000000\t1",
        "G\t4\t3\t4\t", "G\t9\t1\t1 ", "G\t9\t1\t",
    )] + [("G\t04\t00001\t0000", source(4, 1, 0)), (command(9, 0), source(9, 0))]


def controls():
    return [(command(4, 0), source(4, 0)), edges()[2], edges()[-1]]


def population():
    return [(command(n, seed), source(n, seed))
            for n, seeds in ((4, SMALL), (9, LARGE)) for seed in seeds]


def check(commands):
    valid = population()
    records, expected = zip(*valid)
    require((len(SMALL), len(LARGE)) == (100, 32) and len(set(records)) == 132, "sources")
    require(len({text.split("|")[2] for text in expected}) == 132, "repeated puzzle")
    require(sha256(encode(expected)).hexdigest() == DIGEST, "generator drift")
    print("generator seeds 4x4 0,999999999,96001..96098 9x9 96101..96132")
    tests = valid + edges()
    data, answers = zip(*tests)
    produced = batches(commands, encode(data))
    for name, output in produced.items():
        compare("generated " + name, encode(answers), output)
    good, bad = geometry_controls()
    source_checks = run(commands["rust"] + ["source"], encode([*expected, *good, *bad]))[0]
    compare("independent source geometry", b"true\n" * (len(expected) + len(good)) +
            b"false\n" * len(bad), source_checks)
    reports = []
    for row in expected:
        puzzle = row.split("|")[2]
        reports.append("V\t" + puzzle + "\t" + puzzle.split()[2])
    outputs = batches(commands, encode(reports))
    for name, output in outputs.items():
        compare("source solution " + name, b"ok\n" * 132, output)
    changed_answer(encode(expected), encode([expected[1], *expected[1:]]))
    subset = (0, 1, 100, 131)
    sample = encode(records[i] for i in subset)
    sample_out = encode(expected[i] for i in subset)
    measure(commands, sample, dict.fromkeys(commands, sample_out))
    print("source output", DIGEST, "geometry controls accepted", len(good), "refused", len(bad))
    print("generator complete expected=274 completed=274 small=100 large=32 edges=10 grids=132")
