"""Compare a single serial reference to three grants on identical checked IR."""
from pathlib import Path
import os
import re
import subprocess
import time

from schedule import batches, revisions, changes, accounting


def workloads(frame):
    for w in range(1, 5):
        for order in ("forward", "reverse"):
            for a, b, m, step in [
                ("$a", "[=1|$b|[=2|$c|$a]]", 9, 2),
                ("$a", "$a", 0, 2),
                ("$a$b$a", "[%3=2|$b$a|$a$a$b]", 8, 1),
            ]:
                cmd = f"parallel {m} {w} {step} {order}"
                expected = "fr K\n" + batches(a, b, m, w, step, order == "reverse", True)
                yield frame(cmd, a, b), expected, f"{cmd}\t{a}\t{b}\n"
    for order in ("forward", "reverse"):
        cmd = f"parallel 1000000000 2 12 {order}"
        a, b = "$file", "[=999999999|$item|$file]"
        expected = "fr K\n" + batches(a, b, 10**9, 2, 12, order == "reverse", True)
        yield frame(cmd, a, b), expected, f"{cmd}\t{a}\t{b}\n"
        versions = ["[=9|$x|$a]", "[=9|$x|$a]", "[=7|$z|$a]", "[=9|$x|$a]"]
        data, expected = revisions({"K": "$a"}, [{"K": x} for x in versions],
                                   10, 2, 2, order == "reverse")
        yield (data.replace("edit ", "revise "), expected,
               f"revise 10 2 2 {order}\t$a\t" + "\t".join(versions) + "\n")
    for a, b, m, w, step in [
        ("$a", "[=1|$x|$a]", 120, 2, 2),
        ("[=60|$a|[=0|$a|$a]]", "[=60|$a|$a]", 10**9, 4, 20),
        ("$a", "[=0|$a|$b]", 1, 3, 1),
        ("$a", "[=999999999|$b|$a]", 10**9, 2, 31),
    ]:
        yield frame(f"explain {m} {w} {step} reverse", a, b), accounting(a, b, m, w, step, True), None
    for request, answer in changes():
        if request.startswith("audit"):
            yield request.replace("audit ", "validate "), answer, None
    for bad, error in [("parallel 1 2 0 forward", "allowance"),
                       ("parallel 1 0 1 reverse", "slots")]:
        yield frame(bad, "$a", "$b"), f"error request 1 1 {error}\n", None
    yield frame("parallel 4 2 1 forward", "$a", "[=0||"), "error fr 1 8 close\n", None


def emit(compiler, flags, here, work, run):
    ir = work / "tasks.vvair"
    run([compiler, "ir", here / "main.vva", *flags, "-o", ir])
    bodies = ir.read_text().split('\nfn "')
    for owner in ["$std::task::spawn<", "$std::slice::visit_chunks<"]:
        sites = [m for body in bodies if body.startswith(owner)
                 for m in re.findall(r"^@\S+ par$", body, re.MULTILINE)]
        assert sites, f"no paired call in {owner}"
        print(owner, *sites)
    return ir


def sample(exe, work, data, expected):
    # Repeated complete requests prolong the sampling window. Collect the
    # entire output in a file, so the observer cannot deadlock on a pipe.
    copies = 48
    source, dest = work / "repeat.in", work / "repeat.out"
    source.write_bytes(data * copies)
    assert source.stat().st_size <= 1048576 and len(expected) * copies <= 8388608
    peak = 0
    with source.open("rb") as inp, dest.open("wb") as out:
        with subprocess.Popen([exe], stdin=inp, stdout=out) as child:
            tasks = Path(f"/proc/{child.pid}/task")
            deadline = time.monotonic() + 20
            try:
                while child.poll() is None:
                    if time.monotonic() >= deadline:
                        raise TimeoutError("sampling deadline")
                    try:
                        peak = max(peak, len(os.listdir(tasks)))
                    except FileNotFoundError:
                        break
                    time.sleep(0.0001)
                child.wait(timeout=1)
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait()
        assert child.returncode == 0
    assert dest.read_bytes() == expected * copies
    return peak


def threads(engine, compiler, flags, work, ir, model, run, frame, compare):
    cases = list(workloads(frame))
    requests = [s for s, _, _ in cases]
    data = "".join(requests).encode()
    reference = data.replace(b"parallel ", b"first ").replace(
        b"revise ", b"edit ").replace(b"validate ", b"audit ").replace(b"explain ", b"summary ")
    expected = "".join(s + ".\n" for _, s, _ in cases).encode()
    inputs = "".join(s for _, _, s in cases if s).encode()
    wanted = "".join(s + ".\n" for _, s, line in cases if line).encode()
    compare("scoped-rust", run([model], inputs), wanted, inputs.splitlines())
    base = [compiler, "run", ir, *flags, "--engine", engine, "--grant", "input", "--grant", "out"]
    serial = run(base + ["--grant", "threads=1"], reference)
    compare(f"{engine}-serial", serial, expected, requests)
    for width in (1, 2, 4):
        grants = ["--grant", f"threads={width}"]
        got = run(base + grants, data)
        compare(f"{engine}-threads-{width}", got, serial, requests)
        print(f"{engine} grant={width}, slots=1..4, serial match {len(cases)}/{len(cases)}")
        if engine == "native":
            exe = work / f"sample-{width}"
            run([compiler, "build", ir, *flags, "--grant", "input", "--grant", "out",
                 *grants, "-o", exe])
            peak = sample(exe, work, data, expected)
            print(f"native grant={width} sampled Linux tasks={peak}, including owner")
    print(f"Rust scoped workers matched {len(inputs.splitlines())} valid requests")
