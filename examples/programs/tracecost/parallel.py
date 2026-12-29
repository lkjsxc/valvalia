"""Check the emitted worker pair, both schedules, and a wrong-version mutant."""
from collections import Counter
from pathlib import Path
import shutil
import subprocess
import time

import oracle

HERE = Path(__file__).resolve().parent
FIX = HERE / "fixtures"


def paired(ir):
    text = ir.read_text()
    if not text.startswith("valvalia-ir 1\n"):
        raise ValueError("unexpected IR version")
    types = [row for row in text.splitlines() if row.startswith("type ")]
    reader = next(i for i, row in enumerate(types) if row.startswith('type "worker::Reader" '))
    functions = text.split("\nfn ")[1:]
    for index, body in enumerate(functions):
        header, *code = body.splitlines()
        if not header.startswith('"$std::slice::visit_chunks<') or f"T=t{reader};" not in header:
            continue
        for i, row in enumerate(code):
            if row.endswith(" par"):
                calls = [line.split() for line in code[i+1:i+3]]
                if len(calls) == 2 and all(c[1] == "call" and int(c[3]) == index for c in calls):
                    print(f"IR Reader t{reader} | {row} |", *code[i+1:i+3], sep=" ")
                    return
    raise AssertionError("missing paired calls for the reader slice")


def census(binary, width, tmp, compare):
    # Use files so that blocked pipes cannot stall the child during sampling.
    from speed import workload
    body = workload(6, 32, 64)
    expected = (oracle.replay("shared\n" + body) + "%%\n").encode()
    orders = ["parallel", "reverse"] * 16
    data = "\n%%\n".join(mode + "\n" + body.rstrip("\n") for mode in orders) + "\n"
    trace = tmp / "repeated.trace"
    trace.write_text(data)
    report = tmp / "repeated.out"
    counts = Counter()
    with trace.open("rb") as src, report.open("wb") as dst:
        with subprocess.Popen([binary], stdin=src, stdout=dst) as child:
            try:
                deadline = time.monotonic() + 30
                status = Path(f"/proc/{child.pid}/status")
                while child.poll() is None:
                    if time.monotonic() >= deadline:
                        raise TimeoutError("native thread sample")
                    try:
                        for line in status.read_text().splitlines():
                            if line.startswith("Threads:"):
                                counts[int(line.split()[1])] += 1
                                break
                    except ProcessLookupError:
                        break
                    except FileNotFoundError:
                        break
                    time.sleep(0.0002)
            finally:
                if child.poll() is None:
                    child.kill()
                child.wait()
            if child.returncode or not counts:
                raise AssertionError((child.returncode, counts))
    compare("native repeated schedules", report.read_bytes(), expected * len(orders))
    print(f"native grant {width} | 32/32 reports | thread counts and observations {dict(counts)}")


def mutation(tmp, command, engine, execute, compare):
    # Change only the version used for resolution. Batch stamps and release
    # notices still describe the queued version. Require an otherwise exact reply.
    data = (FIX / "wrong.trace").read_bytes()
    expected = (oracle.replay(data.decode()) + "%%\n").encode()
    correct = execute(command(HERE / "main.vva"), data)
    compare("original", correct, expected)
    other = tmp / "latest"
    other.mkdir()
    for path in HERE.glob("*.vva"):
        shutil.copyfile(path, other / path.name)
    store = other / "store.vva"
    with store.open("a") as out:
        out.write("\nimpl Store { pub fn latest(&self) -> usize { self.current } }\n")
    worker = other / "worker.vva"
    source = worker.read_text()
    lookup = "store.borrow(batch.version, self.id)"
    if source.count(lookup) != 1:
        raise AssertionError("missing version lookup")
    worker.write_text(source.replace(lookup, "store.borrow(store.latest(), self.id)"))
    wrong = execute(command(other / "main.vva"), data)
    try:
        compare("latest", wrong, expected)
    except AssertionError:
        pass
    else:
        raise AssertionError("latest lookup unexpectedly passed")
    if b"total 2 10\nhot parse 7 7\nhot draw 3 3\n" not in correct:
        raise AssertionError(correct)
    changed = expected.replace(b"frame 0 1 0 7 parse\n", b"frame 0 1 0 7 draw\n")
    changed = changed.replace(b"hot parse 7 7\nhot draw 3 3\n", b"hot draw 10 10\n")
    compare("exact mutation", wrong, changed)
    for kind, report in [("original PASS", correct), ("latest FAIL as expected", wrong)]:
        print(engine, kind, "|", " | ".join(report.decode().splitlines()[:-1]))


def check(tmp, compiler, options, grants, engine, execute, compare, serial):
    ir = tmp / "workers.vvair"
    subprocess.run([compiler, "ir", HERE / "main.vva", *options, "-o", ir],
                   check=True, timeout=50)
    paired(ir)

    def command(source):
        return [compiler, "run", source, *options, "--engine", engine, *grants]

    schedules = [(case.split("\n", 1)[1], reply) for case, reply in serial
                 if case.startswith("shared\n") and "\nrun stalled\n" not in case]
    if len(schedules) < 5:
        raise AssertionError("missing serial schedules")
    requests = []
    responses = []
    for mode in ("parallel", "reverse"):
        for body, reply in schedules:
            requests.append(mode + "\n" + body.rstrip("\n"))
            responses.append(reply + "%%\n")
    data = ("\n%%\n".join(requests) + "\n").encode()
    for width in (1, 2):
        permit = ["--grant", f"threads={width}"]
        actual = execute(command(ir) + permit, data)
        compare(f"{engine} threads={width}", actual, "".join(responses).encode())
        print(engine, "grant", width, "| both orders match serial |", len(requests), "reports")
        if engine == "native":
            binary = tmp / f"readers-{width}"
            subprocess.run([compiler, "build", ir, *options, *grants, *permit, "-o", binary],
                           check=True, timeout=50)
            census(binary, width, tmp, compare)
    mutation(tmp, command, engine, execute, compare)
