"""Matched replay and reverse-search requests, including work accounting."""
from bisect import bisect_right
import platform
from oracle import Snapshot, val


def workloads():
    root = "symbols f g x\n0 1 enter f\n0 2 set x 1\n"
    deep = root + "0 1 enter f\n"*44 + "0 2 set x 9\n" + "0 3 return\n"*44
    idle = root + "1 1 enter g\n" + "".join(f"1 2 set x {i}\n" for i in range(96))
    switch = root + "1 1 enter g\n" + "".join(f"{i%2} 2 set x {i//4}\n" for i in range(96))
    for title, trace in [("deep", deep), ("idle", idle), ("switch", switch)]:
        size = len(trace.splitlines())-1
        yield title, trace, [size, size-3, 32, 1, 47, size-9, 56, size-2]


def answers(snapshot, goals, indexed):
    writes = snapshot.writes((0, 1, "x"))
    visited = compared = payload = 0
    if indexed:
        for state in snapshot.states[8::8]:
            payload += 8 * (2*len(state) + sum(3 + 2*len(f[2]) for s in state for f in s))
    rows = []
    for stop in goals:
        visited += stop%8 if indexed else stop
        s = snapshot.states[stop]
        upper = bisect_right(writes, stop)
        hit = writes[upper-1] if upper else 0
        if indexed:
            # Count the length of the path through a balanced search tree.
            start, size = 0, len(writes)
            while size:
                mid = size//2
                compared += 1
                if upper > start+mid:
                    start, size = start+mid+1, size-mid-1
                else:
                    size = mid
            compared += bool(hit)
        else:
            compared += stop-hit+bool(hit)
        old = snapshot.states[hit-1][0][0][2].get("x") if hit else None
        new = snapshot.states[hit][0][0][2]["x"] if hit else None
        rows.append(f"{stop} {len(s[0])} {len(s[1])} {s[0][-1][0]} {hit} {val(old)} {val(new)}")
    return [visited, payload, compared], rows


def measure(engine, model, command, run):
    source = ""
    expected = []
    for title, trace, goals in workloads():
        source += trace+"probes "+" ".join(map(str, goals))+"\n"
        for indexed in [False, True]:
            work, rows = answers(Snapshot(trace), goals, indexed)
            expected.append((title, indexed, work, rows))
    times = {}
    for name, cmd in [("Rust", [model, "speed"]), (engine, command)]:
        lines = run(cmd, source.encode()).decode().splitlines()
        for title, indexed, work, rows in expected:
            *counts, elapsed = map(int, lines.pop(0).split())
            if counts != work or lines[:len(rows)] != rows or elapsed <= 0:
                raise ValueError((name, title, indexed, work, counts, rows, lines[:len(rows)]))
            del lines[:len(rows)]
            times[name, title, indexed] = elapsed
        if lines:
            raise ValueError("trailing timing output")
    print(f"host {platform.node()} {platform.machine()}, 6/6 query sets matched, 48 answers")
    for title, indexed, work, _ in expected:
        print("timing", title, "index" if indexed else "zero", *work,
              "rust_ns", times["Rust",title,indexed], engine+"_ns", times[engine,title,indexed])
