"""Score-kernel measurements. Keep timing and matching independent."""
from pathlib import Path
import platform
from statistics import median

from oracle import Search

WORKLOADS = {
    "chain": "R A:R B:A C:B D:C E:D F:E T:F",
    "fork": "R A:R B:R C:R D:R E:R F:R T:A,B,C,D,E,F",
    "merge": "R A:R B:R C:A,B D:C E:C F:D,E T:F,B",
}
REPEATS = 3


def expected(graph, retain):
    model = Search(graph)
    for step in range(4):
        if step:
            model.report("skip" if step == 3 else "pass", model.names[step])
        if not retain:
            model.previous = None
        model.summary(1, 2)
        text = model.stats
        for worst, squares, _, tests in sorted(model.scores(2))[:2]:
            second = tests[1] if len(tests) == 2 else 0
            text += f" {tests[0]}+{second}={worst}/{squares}"
        yield text


def measure(engine, run, compiler, flags, grants, rust, work):
    source = Path(__file__).with_name("speed.vva")
    data = ("\n".join(WORKLOADS.values()) + "\n").encode() * REPEATS
    rows = [row for graph in WORKLOADS.values() for retain in (False, True)
            for row in expected(graph, retain)]
    (work / "speed-input.txt").write_bytes(data)
    (work / "speed-expected.txt").write_text(("\n".join(rows) + "\n") * REPEATS)
    cmd = [compiler, "run", source, *flags, "--engine", engine, *grants, "--grant", "clock"]
    checked = {}
    for label, argv in [("rust", [rust, "--speed"]), (engine, cmd)]:
        raw = run(argv, data)
        (work / f"{label}-speed.txt").write_bytes(raw)
        times = []
        for i, line in enumerate(raw.decode().splitlines()):
            ns, actual = line.split(" ", 1)
            if actual != rows[i % len(rows)] or int(ns) <= 0:
                raise ValueError(f"{label} timing row {i} {line} vs {rows[i % len(rows)]}")
            times.append(int(ns))
        if len(times) != len(rows)*REPEATS or not times:
            raise ValueError(f"{label} partial timing measurements")
        checked[label] = times
    print(f"host={platform.node()} {platform.machine()} timing rows {len(times)}/{len(times)} each")
    for label, times in checked.items():
        for i, shape in enumerate(WORKLOADS):
            for j, variant in enumerate(["rebuild", "retain"]):
                start = 8*i + 4*j
                totals = [sum(times[k:k+4]) for k in range(start, len(times), len(rows))]
                counts = [list(map(int, row.split()[1:8:2])) for row in rows[start:start+4]]
                visits, scores, groups, reply = zip(*counts)
                print(f"speed {label} {shape} {variant} ns={median(totals)} "
                      f"visits={sum(visits)} scores={sum(scores)} "
                      f"peak_groups={max(groups)} reply={sum(reply)}", flush=True)
    return len(times)
