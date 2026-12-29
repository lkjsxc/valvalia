"""Cross-check tagged output and sample native Linux task counts."""
from pathlib import Path
import re
import subprocess
import time

import oracle


def trials():
    # Each row has a serial twin and both owner examination orders.
    for slots in range(1, 5):
        for p in oracle.bands():
            sizes = [p.h] if p.h == 1 else [1, 0, p.h-2, 1]
            yield p, sizes, slots, 0, 0
    for fault in range(1, 13):
        yield oracle.textured(5, 6, 3, 1), [3, 1, 2], 2, fault, 2
    for slots in (1, 3, 4):
        yield oracle.textured(5, 5, 1, 1), [3, 2], slots, 9, 1
    # The two best costs within the first slot tie. Reject losing the
    # runner-up on the left, or reversing the equal-cost pair on the right.
    flat = oracle.Scene(4, 1, 3, 0, 1, [5]*4, [5]*4)
    for fault in (7, 8):
        yield flat, [1], 2, fault, 0
    # A changing occlusion across the second slot on a radius-one row.
    p = oracle.textured(7, 5, 4, 1)
    p.right[9:12] = [0, 255, 0]
    yield p, [1, 1, 1, 1, 1], 2, 2, 3


def cases():
    for args in trials():
        for reverse in (0, 1):
            yield oracle.retry_case(*args, mode=13, reverse=reverse)
    p = oracle.textured(4, 4, 2, 1)
    yield oracle.stream(p, [3, 1], 13, [2, 0, 0, 1], cut=1)
    yield oracle.stream(p, [3, 1], 13, [2, 0, 0, 0], suffix=" 99")
    yield "13 0 3 1 1 0 1 2 0 0 2", "error 11 order\n"
    yield "13 0 3 1 1 0 1 0", "error 8 slots\n"
    yield "13 0 3 1 1 0 1 1 1 0 0 1 1", "error 10 scenario\n"


def encode(items):
    data = "".join(line+"\n" for line, _ in items).encode()
    expected = "".join(answer+".\n" for _, answer in items).encode()
    return data, expected


def sample(program, work, slots, grant):
    p = oracle.textured(7, 5, 4, 1)
    data, reply = encode([oracle.retry_case(p, [3, 2], slots, 2, 1, mode=13, reverse=1)])
    repeats = 192
    source = work / "repeat.in"
    target = work / "repeat.out"
    source.write_bytes(data*repeats)
    samples = []
    with source.open("rb") as f, target.open("wb") as g:
        proc = subprocess.Popen([program], stdin=f, stdout=g)
        tasks = Path("/proc") / str(proc.pid) / "task"
        deadline = time.monotonic() + 90
        try:
            while proc.poll() is None:
                if time.monotonic() > deadline:
                    raise TimeoutError("native thread sample")
                try:
                    n = sum(1 for _ in tasks.iterdir())
                    if n:
                        samples.append(n)
                except FileNotFoundError:
                    break
                time.sleep(0.0002)
            if proc.wait(timeout=5):
                raise ValueError("thread sample exit")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    if not samples or target.read_bytes() != reply*repeats:
        raise ValueError("missing thread samples or wrong repeated reply")
    print(f"native grant={grant} slots={slots} peak={max(samples)} samples={len(samples)} "
          f"expected={repeats} completed={repeats} full repeated replies", flush=True)


def check(run, compare, root, work, compiler, flags, engine, rust):
    ir = work / "parallel.vvair"
    run([compiler, "ir", root / "main.vva", *flags, "-o", ir])
    text = ir.read_text()
    methods = []
    for body in re.split(r"(?m)^fn ", text)[1:]:
        if re.search(r"(?m)^@[^ ]+ par$", body):
            methods.append(body.split("<", 1)[0].strip('"'))
    if ("$std::task::spawn" not in methods or "$std::slice::visit_chunks" not in methods
            or 'fn "$std::task::update<' not in text):
        raise ValueError(f"missing paired calls {methods}")
    print(f"IR paired calls {methods}", flush=True)
    serial = [oracle.retry_case(*args) for args in trials()]
    requests = list(cases())
    if len(serial) != 42 or len(requests) != 89:
        raise ValueError("thread case census")
    data, wanted = encode(requests)
    serial_in, serial_out = encode(serial)
    args = ["--grant", "input", "--grant", "out"]
    cmd = [compiler, "run", ir, *flags, "--engine", engine, *args]
    compare("scoped-rust", run([rust], data), wanted)
    compare("serial", run(cmd + ["--grant", "threads=1"], serial_in), serial_out)
    for i, (_, expected) in enumerate(serial):
        if any(reply != expected for _, reply in requests[2*i:2*i+2]):
            raise ValueError(f"ordered trial differs at {i}")
    print(f"{engine} serial expected=42 completed=42 and Rust scoped expected=89 completed=89", flush=True)
    for width in (1, 2, 4):
        grant = ["--grant", f"threads={width}"]
        compare(f"{engine}-{width}", run(cmd + grant, data), wanted)
        if run([compiler, "run", root / "fixtures/paired.vva", *flags,
                "--engine", engine, *grant]):
            raise ValueError("smaller paired call")
        print(f"{engine} grant={width} slots=1..4 expected=89 completed=89 results=89 "
              "serial parity, paired twin passed", flush=True)
        if engine == "native":
            program = work / f"native-{width}"
            run([compiler, "build", ir, *flags, *args, *grant, "-o", program])
            for slots in (2, 4):
                sample(program, work, slots, width)
