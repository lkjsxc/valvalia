"""Compare the same reports with sequential and scoped dispatch."""
from itertools import product
import os
from pathlib import Path
import re
import subprocess
import time

from oracle import layout, solve, spec, stops

HERE = Path(__file__).resolve().parent


def winning_list(bars, saw, sizes):
    best = solve(bars, saw, sizes)
    if best is None:
        return "none"
    return layout(bars, saw, sizes, best[2], dict.fromkeys(bars, 0), 0)[0]


def examples():
    rows = []
    jobs = [({5: 11, 8: 12}, 1, (5, 5)), ({5: 2, 1: 3, 8: 4}, 1, (1, 2, 4)),
            ({4: 5, 3: 5, 2: 5, 1: 5}, 1, (2, 2, 2)),
            ({7: 5, 1: 6, 2: 6}, 2, (4, 3, 5, 1)),
            ({4: 7, 3: 4}, 2, (4, 2)), ({3: 7}, 1, ())]
    # One branch group may have more or fewer bars than its neighbour.
    # Even a winning candidate on the first pass needs all other replies.
    for job in jobs:
        wanted = winning_list(*job)
        for width, (budget, order) in product(range(1, 5),
                                              [(1, "normal"), (2, "reverse"), (9, "zero")]):
            rows.append((f"work {spec(*job)} {width} {budget} 100 {order}", wanted))
    for job in [({1: 11, 2: 8}, 1, (5, 8, 5)), jobs[1], jobs[2]]:
        for query, wanted in stops(*job):
            count = query.split()[-1]
            rows.append((f"resume {spec(*job)} 2 2 100 reverse {count} 3 3 100 zero", wanted))
    return rows


def paired(ir):
    lines = ir.read_text().splitlines()
    if lines[0] != "valvalia-ir 1":
        raise AssertionError(lines[0])
    owner = ""
    sites = {}
    for line in lines:
        if line.startswith("fn "):
            owner = line.split('"')[1].split("<")[0]
        if re.fullmatch(r"@\S+ par", line):
            sites[owner] = line
    for name in ("$std::task::spawn", "$std::slice::visit_chunks"):
        print(name, sites[name])


def sample(binary, work, threads, width, compare):
    job = ({1: 5, 2: 5, 3: 5, 4: 5}, 1, (2,) * 6)
    query = f"work {spec(*job)} {width} 2000 4 normal"
    repeated = 200
    source = work / "repeated.txt"
    answer = work / "repeated.out"
    source.write_text((query + "\n") * repeated)
    peak = polls = 0
    with source.open() as inp, answer.open("w") as out:
        proc = subprocess.Popen([binary], stdin=inp, stdout=out)
        try:
            deadline = time.monotonic() + 60
            while proc.poll() is None:
                if time.monotonic() > deadline:
                    raise TimeoutError(binary)
                try:
                    peak = max(peak, len(os.listdir(f"/proc/{proc.pid}/task")))
                    polls += 1
                except FileNotFoundError:
                    break
                time.sleep(0.0005)
            if proc.wait(timeout=2):
                raise RuntimeError(f"{binary} exited {proc.returncode}")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    compare("sample", answer.read_text(), [(query, winning_list(*job))] * repeated)
    if not peak:
        raise AssertionError("no native thread samples")
    print(f"native threads={threads} slots={width} jobs={repeated} polls={polls} peak={peak}")


def check(engine, work, rows, compiler, flags, grants, execute, compare, batch):
    ir = work / "threaded.vvair"
    entry = ["--entry", "threaded", *flags]
    execute([compiler, "ir", HERE / "main.vva", *entry, "-o", ir])
    paired(ir)
    for threads in [1, 2, 4]:
        args = [ir, *entry, *grants, "--grant", f"threads={threads}"]
        output = execute([compiler, "run", *args, "--engine", engine], batch(rows))
        compare(f"{engine} threads={threads}", output, rows)
        print(f"{engine} threads={threads} matched={len(rows)}")
        if engine == "native":
            binary = work / f"threaded-{threads}"
            execute([compiler, "build", *args, "-o", binary])
            for width in (2, 4):
                sample(binary, work, threads, width, compare)
    return len(rows) * 3
