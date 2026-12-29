"""Compare output before printing any timings."""
from pathlib import Path
from socket import gethostname
from statistics import median
from string import ascii_uppercase
from oracle import answer


def workloads():
    for label in ["equal", "distinct", "cancel", "sweep"]:
        rows = []
        if label in ("equal", "distinct"):
            for k, i in enumerate(ascii_uppercase):
                p = 50 if label == "equal" else 50 + (k * 7) % 13
                side = "S" if k < 13 else "B"
                rows.append(f"N X {i} {side} {p if k < 13 else 90} 2")
        if label == "cancel":
            rows.extend(f"N X {i} B {10 + k % 4} 3" for k, i in enumerate(ascii_uppercase))
            rows.extend(f"C X {i}" for i in ascii_uppercase[::-1])
        if label == "sweep":
            rows.extend(f"N X {i} S {k+1} 3" for k, i in enumerate(ascii_uppercase[:-1]))
            rows.append("N X Z B 30 80")
        line = "11 X 1 12 0 0" + "".join(f"|{j} {r}" for j,r in enumerate(rows,1))
        yield label, line


def reference(line):
    lines = answer(line).splitlines(keepends=True)
    trades = "".join(s for s in lines if s.startswith(("step ", "trade ")))
    last = [s for s in lines if s.startswith("book ")][-2:]
    end = lines[next(i for i,s in enumerate(lines) if s.startswith("why ")):]
    return trades, trades + "".join(last + end)


def parse(raw, cases, rust, repeat):
    rows = raw.decode().split(".\n")
    assert rows.pop() == "" and len(rows) == repeat * len(cases) * 3
    results = {}
    for iteration in range(repeat):
        for label, line in cases:
            short, full = reference(line)
            for variant in ["scan", "linear", "queue"]:
                stats, body = rows.pop(0).split("\n", 1)
                assert body == (short if rust else full), (label, variant, body[:300])
                prefix, name, *numbers = stats.split()
                assert (prefix, name) == ("stats", variant)
                *cost, ns = map(int, numbers)
                assert len(cost) == 5 and ns > 0 and cost[-1] == short.count("trade ") * 2
                counts, times = results.setdefault((label, name), (cost, []))
                assert counts == cost
                times.append(ns)
    return results


def benchmark(cmd, model, run, engine, work):
    cases = list(workloads())
    repeat = 3
    data = "".join(line+"\n" for _,line in cases).encode() * repeat
    (work / "timing.in").write_bytes(data)
    rust = run([model, "--bench"], data)
    measured = run([*cmd[:2], Path(cmd[2]).with_name("profile.vva"), *cmd[3:],
                    "--grant", "clock"], data)
    (work / (engine + ".timing")).write_bytes(measured)
    a = parse(rust, cases, True, repeat)
    b = parse(measured, cases, False, repeat)
    assert a.keys() == b.keys()
    for k in a:
        assert a[k][0] == b[k][0], (k, a[k][0], b[k][0])
    print(f"host {gethostname()} median of {repeat}, ns excluding compile, parse, rendering")
    print("work variant id_reads candidates edits copied_bytes receipts rust_ns engine_ns")
    for k, (counts, samples) in b.items():
        print(*k, *counts, median(a[k][1]), median(samples))
    print(f"complete {len(b)*repeat} timed replays per implementation")
    reduced = run([*cmd[:2], Path(cmd[2]).with_name("reduced.vva"), *cmd[3:-4]])
    assert reduced == b"768\n", reduced
