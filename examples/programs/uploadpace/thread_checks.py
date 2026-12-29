"""Compare both slot passes to serial ledgers and inspect their emitted calls."""
import itertools
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

import oracle

HERE = Path(__file__).resolve().parent


def samples():
    rows = list(oracle.workloads(HERE / "fixtures/team.txt"))
    yield from rows
    for n, layout, order in itertools.product(range(1, 5), ("block", "striped"), ("forward", "reverse")):
        for row, expected in rows:
            yield f"team {n} {layout} {order} " + row.split(" ", 1)[1], expected
    for line, diagnostic in [
        ("team 0", "range 2"),
        ("team 5", "range 2"),
        ("team 2 all", "layout 3"),
        ("team 2 striped", "missing 4"),
        ("team 2 striped backwards", "order 4"),
    ]:
        yield line, f"error {diagnostic}\n"
    # A closed name in each slot. File order wins even with reversed replies.
    for order in ("forward", "reverse"):
        yield (f"team 2 striped {order} 2 2 2 2 0 1 1 1 1 1 0 start 0 A 1 0 start 1 B 1 "
               "1 cancel B 1 cancel A"), "error closed 27\n"


def pairs(path):
    text = path.read_text()
    assert text.startswith("valvalia-ir 1\n")
    functions = text.split('\nfn "')[1:]

    def child(body, name):
        targets = [int(i) for i in re.findall(r"^@\S+ call \d+ (\d+)", body, re.M)]
        found, = [functions[i] for i in targets if functions[i].startswith(name)]
        return found

    def paired(body, name):
        left, right = re.search(r"^@\S+ par\n@\S+ call \d+ (\d+).*\n@\S+ call \d+ (\d+)",
                                body, re.M).groups()
        assert all(functions[int(i)].startswith(name) for i in (left, right))

    for phase in ("offers", "grants"):
        root, = [body for body in functions if body.startswith(f"workers::{phase}$")]
        update = child(root, "$std::task::update<")
        child(update, "$std::task::join$")
        paired(child(update, "$std::task::spawn<"), "$std::task::run<")
        each = child(root, "$std::slice::par_for_each<")
        chunks = child(each, "$std::slice::par_chunks_mut_with<")
        paired(child(chunks, "$std::slice::visit_chunks<"), "$std::slice::visit_chunks<")
    print("IR offer and grant paths each reach update, paired spawn, join and paired slice calls")


def observe(binary, width, work, tests):
    # File-backed stdin and stdout avoid blocking on the sampling parent.
    rows = [(row, answer) for row, answer in tests
            if row.startswith(("team 2 block reverse 5 ", "team 4 striped reverse 5 "))]
    assert len(rows) == 2
    repeats = 64
    expected = "".join(text + ".\n" for _, text in rows).encode() * repeats
    with tempfile.TemporaryFile(dir=work) as source, tempfile.TemporaryFile(dir=work) as dest:
        source.write("".join(row + "\n" for row, _ in rows).encode() * repeats)
        source.seek(0)
        with subprocess.Popen([binary], stdin=source, stdout=dest) as child:
            tasks = Path("/proc") / str(child.pid) / "task"
            deadline = time.monotonic() + 60
            high = count = 0
            try:
                while child.poll() is None:
                    if time.monotonic() > deadline:
                        raise TimeoutError("native task sampling")
                    try:
                        high = max(high, len(os.listdir(tasks)))
                    except FileNotFoundError:
                        break
                    count += 1
                    time.sleep(0.0002)
                if child.wait(timeout=5) != 0:
                    raise RuntimeError("native sample failed")
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait()
        dest.seek(0)
        assert dest.read() == expected
    assert high > 0
    print(f"native threads={width}, {2*repeats} ledgers matched, {count} samples, peak {high} Linux tasks")


def verify(engine, model, compiler, flags, run, compare, work):
    tests = list(samples())
    data = "".join(row + "\n" for row, _ in tests).encode()
    compare("scoped Rust", run([model], data), tests)
    ir = work / "team.vvair"
    run([compiler, "ir", HERE / "main.vva", *flags, "-o", ir])
    pairs(ir)
    for width in (1, 2, 4):
        grants = ["--grant", "input", "--grant", "out", "--grant", f"threads={width}"]
        cmd = [compiler, "run", ir, *flags, "--engine", engine, *grants]
        compare(f"{engine} team {width}", run(cmd, data), tests)
        print(f"{engine} threads={width}, {len(tests)} serial, slot and error cases matched Python and Rust")
        if engine == "native":
            binary = work / f"team-{width}"
            run([compiler, "build", ir, *flags, *grants, "-o", binary])
            observe(binary, width, work, tests)
    run([compiler, "run", HERE / "protocol.vva", *flags, "--engine", engine, "--grant", "threads=2"])
    print(engine, "malformed replies rejected and original batches accepted")
