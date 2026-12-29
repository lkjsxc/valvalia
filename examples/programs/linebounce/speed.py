"""Only expose timings after the operation counts agree for every variant."""
import platform
import sys

from check import ROOT, WORK, V, FLAGS, run
from oracle import Trace


def workloads():
    ops = ((0, "W", 0), (1, "W", 1)) * 4
    yield Trace(((0, "R", 0),) * 8)
    yield Trace(ops)
    yield Trace(tuple((i % 4, "R", i % 2) for i in range(8)), cores=4)
    yield Trace(ops, offsets=(0, 2))


def counts(t, variant):
    rows = [line.split() for line in t.answer(1).splitlines()]
    losses = [x for x in rows if x[0] == "lost"]
    events = [x for x in rows if x[0] == "event"]
    runs = sum(x[0] == "run" for x in rows)
    n = len(t.events)
    weight = lambda i: n - int(i) if variant >= 2 else 1
    lookups = sum(weight(x[2]) for x in events)
    invalidations = sum(weight(x[2]) for x in losses)
    live = sum(x[0] == "retire" and x[5] == "-" for x in rows)
    return [lookups, invalidations, lookups + invalidations, live,
            runs if variant % 2 else len(events), runs, sum(x[4] == "hit" for x in events),
            sum(x[5] != "-" for x in events), sum(x[7] == "true" for x in losses),
            sum(x[7] == "false" for x in losses)]


def measure(engine):
    WORK.mkdir(parents=True, exist_ok=True)
    assert (ROOT / "fixtures/speed.in").read_text().splitlines() == [t.source() for t in workloads()]
    rust = WORK / "rust-speed"
    run(["rustc", "--edition=2021", "-O", ROOT / "reference.rs", "-o", rust])
    expected = [[i, v, *counts(t, v)] for i, t in enumerate(workloads()) for v in range(4)]
    for label, command in [
        ("rust", [rust, "--measure"]),
        (engine, [V, "run", ROOT / "main.vva", *FLAGS, "--entry", "measure",
                  "--engine", engine, "--grant", "clock", "--grant", "out", "--grant", "threads=1"]),
    ]:
        raw = run(command)
        rows = [list(map(int, x.split())) for x in raw.splitlines()]
        assert [x[:-1] for x in rows] == expected, rows
        assert all(x[-1] > 0 for x in rows)
        (WORK / f"time-{label}.txt").write_bytes(raw)
        print(platform.node(), label, "16/16 complete", "ns", *[x[-1] for x in rows])


if __name__ == "__main__":
    measure(sys.argv[1])
