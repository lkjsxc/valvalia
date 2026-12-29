"""Observe the IR and the native process. The grant is an upper bound."""
from collections import Counter
from itertools import product
from pathlib import Path
import re
import subprocess
import time

import audit
import oracle


FIX = Path(__file__).resolve().parent / "fixtures"


def check_ir(ir):
    text = ir.read_text()
    paired = []
    for function in text.split("\nfn "):
        if function.startswith('"$std::slice::visit_chunks<'):
            lines = function.splitlines()
            for i, line in enumerate(lines):
                if re.fullmatch(r"@\S+ par", line):
                    left, right = lines[i + 1:i + 3]
                    assert left.split()[1] == right.split()[1] == "call"
                    assert left.split()[3] == right.split()[3]
                    paired.append(line)
    assert paired, "missing paired calls in the worker split"
    print("worker IR", *paired, flush=True)


def matrix():
    original = (FIX / "13.in").read_text()
    expected = (FIX / "13.out").read_text()
    book = {("app", 1): [("lib", 1, 2)], ("lib", 1): [], ("lib", 2): []}
    projects = [("one", [("app", 1, 1), ("lib", 1, 1)], {}, "lib"),
                ("two", [("app", 1, 1), ("lib", 2, 2)], {}, "app"),
                ("stop", [("app", 1, 1)], {}, ""), ("empty", [], {}, "")]
    report = oracle.report(book, projects, {"stop"})
    assert expected.split(".\n")[0].endswith(report)
    data, answer = [], []
    for direction in ("forward", "reverse"):
        current = expected
        if direction == "reverse":
            # Project 1 now sees its real reply before the wrongly routed copy.
            # Only the order of owner actions and these two decisions changes.
            current = current.replace("hold 0 1\ncancel 2 1\n", "cancel 2 1\nhold 0 1\n")
            current = current.replace("ignore 1 reply 0 1 app 1\naccept 1 1 app 1\n",
                                      "accept 1 1 app 1\nignore 1 reply 0 1 app 1\n")
            assert current != expected
        for mode, slots in product(("serial", "parallel"), ("forward", "reverse")):
            order = f"order {mode} {slots} {direction}"
            data.append(original.replace("order parallel forward forward", order))
            answer.append(current)
    return "".join(data), "".join(answer)


def sample(compiler, flags, ir, work, width, execute, compare):
    binary = work / f"parallel-{width}"
    execute([compiler, "build", ir, *flags, "--grant", "input", "--grant", "out",
             "--grant", f"threads={width}", "-o", binary])
    # Files let the parent sample without blocking on either side of a pipe.
    source, output = work / "sample.in", work / "sample.out"
    repeats = 120
    source.write_text((FIX / "13.in").read_text() * repeats)
    counts = Counter()
    with source.open("rb") as stdin, output.open("wb") as stdout:
        with subprocess.Popen([binary], stdin=stdin, stdout=stdout) as child:
            deadline = time.monotonic() + 20
            path = Path(f"/proc/{child.pid}/status")
            try:
                while child.poll() is None:
                    if time.monotonic() > deadline:
                        raise TimeoutError("native thread sample")
                    try:
                        status = path.read_text()
                        count = int(re.search(r"Threads:\s+(\d+)", status).group(1))
                        counts[count] += 1
                    except (FileNotFoundError, ProcessLookupError):
                        break
                    time.sleep(0.0001)
                assert child.wait(timeout=2) == 0
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait()
    compare(f"sample-{width}", output.read_text(), (FIX / "13.out").read_text() * repeats)
    # The kernel thread census includes tasks outside the user-code
    # interval. Report all observed counts, even those above the grant.
    assert counts and min(counts) >= 1
    if width == 1:
        assert max(counts) == 1
    print(f"native threads grant={width} observed_peak={max(counts)} "
          f"histogram={dict(sorted(counts.items()))} batches={2 * repeats}", flush=True)


def verify(compiler, flags, ir, work, engine, witness, execute, compare):
    check_ir(ir)
    data, expected = matrix()
    compare("scoped Rust", execute([witness], data), expected)
    for width in (1, 2, 4):
        command = [compiler, "run", ir, *flags, "--engine", engine, "--grant", "input",
                   "--grant", "out", "--grant", f"threads={width}"]
        actual = execute(command, data)
        compare(f"{engine}-{width}", actual, expected)
        audit.audit(actual)
        print(f"joined {engine} threads={width} schedules=8 batches=16 Rust=match", flush=True)
        if engine == "native":
            sample(compiler, flags, ir, work, width, execute, compare)
