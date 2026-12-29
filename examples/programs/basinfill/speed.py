"""Measure computation inside each program. Compare outputs before reporting."""
from collections import defaultdict
import platform

import oracle
import strips

KINDS = ["fresh", "lower", "reset", "retain", "query"]


def workloads():
    w, h = 15, 5
    ridge = [[11 if x % 4 == 0 else 2 for x in range(w)] for _ in range(h)]
    for row in ridge:
        row[0] = row[-1] = 14
    ridge[0] = ridge[-1] = [14]*w
    passes = [row[:] for row in ridge]
    for x in range(4, w-1, 4):
        passes[1 + x//4 % 3][x] = x//4 + 3
    yield "ridges", ridge
    yield "passes", passes
    yield "flat", [[5]*w for _ in range(h)]
    yield "pits", [[0 if x % 2 and y % 2 else 9 for x in range(w)] for y in range(h)]


def prepare(request):
    inputs, answers = [], []
    commands = ["open 1 1", "ask far 3 13", "open 3 13", "ask mid 2 7",
                "open 1 7", "ask left 2 2"]
    for label, grid in workloads():
        inputs.append(strips.request_for(request, "rounds", grid, 4, commands))
        extra = set()
        lines = []
        for text in commands:
            op, *args = text.split()
            i = int(args[-2])*len(grid[0]) + int(args[-1])
            if op == "open":
                extra.add(i)
                lines.extend(KINDS[:4])
                lines.append(f"levels {oracle.threshold(grid, extra)}")
            else:
                lines.append("query")
                lines.append(oracle.route(grid, args[0], i, extra).strip())
        answers.append((label, lines))
    return "".join(x + "\n.\n" for x in inputs).encode(), answers


def verify(result, answers):
    frames = result.decode().split(".\n")
    assert frames.pop() == "" and len(frames) == len(answers)
    stats = {}
    raw = []
    for (label, expected), actual in zip(answers, frames):
        rows = actual.splitlines()
        assert len(rows) == len(expected), (label, rows[:1])
        sums = defaultdict(lambda: [0]*5)
        for want, row in zip(expected, rows):
            if want not in KINDS:
                assert row == want, (label, row, want)
                continue
            kind, *values = row.split()
            assert kind == want and len(values) == 5
            numbers = list(map(int, values))
            assert min(numbers) >= 0
            sums[kind] = [a+b for a, b in zip(sums[kind], numbers)]
            raw.append((label, kind, *numbers[:4]))
        stats[label] = sums
    return stats, raw


def report(who, stats):
    for label, sums in stats.items():
        for kind in KINDS:
            print("speed", who, label, kind, *sums[kind])
    for kind in KINDS:
        print("total_ns", who, kind, sum(row[kind][-1] for row in stats.values()))


def check(engine, rust, compiler, flags, grants, here, call, request):
    data, expected = prepare(request)
    cmd = [compiler, "run", here / "profile.vva", *flags, "--engine", engine,
           *grants, "--grant", "clock"]
    stats, counters = verify(call(cmd, data), expected)
    comparison, counts = verify(call([rust], data), expected)
    assert counts == counters, (counts, counters)
    reduced = [compiler, "run", here / "fixtures/reduced.vva", *flags, "--engine", engine,
               "--grant", "clock", "--grant", "out"]
    label, total, elapsed = call(reduced).decode().split()
    assert (label, total) == ("heap", "1560") and int(elapsed) > 0
    print("host", platform.node(), platform.machine(), platform.release())
    print("reduced_ns", engine, elapsed)
    report(engine, stats)
    report("rust", comparison)
    print("speed complete 4 landscapes, 12 openings, 12 verified paths, 60 counter sets")
