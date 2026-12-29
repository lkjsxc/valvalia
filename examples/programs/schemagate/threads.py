"""Run the actual paired program and compare complete revision histories."""
import os
import re
import subprocess
from time import monotonic, sleep

import oracle


def cases(here):
    request = (here/"fixtures/rolling.txt").read_text().strip()
    base, *edits = request.split("|", 1)[1].split("#")
    plain = [(change, None) for change in edits]
    for mode in ["normal", "reverse"]:
        yield request.replace("reverse", mode), oracle.history(("ab", 0), base, plain)
    for mode, error in [("stale", "tag"), ("retag", "contents"), ("drop", "incomplete"), ("duplicate", "duplicate"),
                        ("corrupt", "inputs"), ("misroute", "route")]:
        changes = [(edits[0], error), (edits[0], None)]
        # Keep the two-operation stale test. Isolate structural faults on one operation.
        initial = base if mode == "stale" else "get;-;-;-;-"
        text = initial + "#" + edits[0] + "#" + edits[0]
        yield "threads 0 a,b 100 " + mode + "|" + text, oracle.history(("ab", 0), initial, changes)
    empty = "get;0;- a?=null"
    yield (f"threads 0 a,b 100 idle|{base}#{empty}#{edits[0]}",
           oracle.history(("ab", 0), base, [(empty, None), (edits[0], None)]))
    invalid = "get;2;+|post;3;- b!=0..4"
    yield (f"threads 0 a,b 100 normal|{base}#{invalid}#{edits[0]}",
           oracle.history(("ab", 0), base, [(invalid, "range"), (edits[0], None)]))
    yield f"threads 0 a,b 1 normal|{base}", "error budget"
    cyclic = "get;- a!=0 b?=bool >a,b >b,a;-;- a!=0 b?=bool ~a,b;-"
    yield ("threads 0 a,b 100 reverse|" + cyclic, oracle.history(("ab", 0), cyclic, []))


def sample(exe, tmp, grant, example):
    raw, answer = example
    count = 192
    src, output = tmp/"sample.in", tmp/"sample.out"
    src.write_bytes(b"\x1e".join([raw.encode()]*count))
    peak = samples = 0
    with src.open("rb") as f, output.open("wb") as g:
        with subprocess.Popen([exe], stdin=f, stdout=g) as job:
            deadline = monotonic() + 20
            try:
                while job.poll() is None:
                    if monotonic() > deadline:
                        raise TimeoutError("native sample")
                    try:
                        tasks = len(os.listdir(f"/proc/{job.pid}/task"))
                    except FileNotFoundError:
                        break
                    peak = max(peak, tasks)
                    samples += 1
                    sleep(0.0002)
            finally:
                if job.poll() is None:
                    job.kill()
                job.wait()
            assert job.returncode == 0
    assert samples > 0 and peak > 0
    assert output.read_bytes() == (answer+"\n").encode()*count
    print(f"native grant={grant} slots=2 peak={peak} samples={samples} "
          f"expected={count} completed={count} verified={count} missing=0 complete")


def verify(engine, v, flags, grants, here, tmp, items, run, compare):
    rows = list(cases(here))
    assert rows and items[-len(rows)-1:-1] == rows
    ir = tmp/"program.vvair"
    run([v, "ir", here/"main.vva", *flags, "-o", ir])
    code = ir.read_text()
    calls = re.findall(r"^@\S+ par$", code, re.MULTILINE)
    bodies = [fn for fn in code.split("\nfn ") if fn.startswith('"$std::task::spawn<')]
    assert calls and any(re.search(r"^@\S+ par$", body, re.MULTILINE) for body in bodies)
    print("paired calls", len(calls))
    for width in [1, 2, 4]:
        batch = items if width == 1 else rows
        opts = [*flags, *grants, "--grant", f"threads={width}"]
        if engine == "native":
            exe = tmp/f"gate-{width}"
            run([v, "build", ir, *opts, "-o", exe])
            cmd = [exe]
        else:
            cmd = [v, "run", ir, *opts, "--engine", "interpreter"]
        data = b"\x1e".join(raw.encode() for raw, _ in batch)
        expected = "".join(answer+"\n" for _, answer in batch).encode()
        compare(f"{engine} grant {width}", run(cmd, data), expected, batch)
        print(f"{engine} grant={width} slots=2 histories expected={len(rows)} "
              f"completed={len(rows)} verified={len(rows)} missing=0 complete")
        if engine == "native":
            sample(exe, tmp, width, rows[1])
