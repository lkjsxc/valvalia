"""Compare scoped replies to serial answers and sample the built program."""
import os
from pathlib import Path
import re
import subprocess
import time

import histories
import inspection
import oracle
import strips


def cases(request, fixtures):
    for grid, area, commands in histories.wider():
        expected = oracle.history(grid, area, commands)
        yield request("edit", grid, area, commands), expected, True
        for slots in (1, 2, 3, 4):
            for mode in ("parallel", "reverse"):
                yield strips.request_for(request, mode, grid, slots, commands, area), expected, True
    grid = strips.winding()
    cmd = ["ask bend 1 2", "open 1 4", "ask bend 1 2", "close 1 4", "ask bend 1 2"]
    expected = oracle.history(grid, 1, cmd)
    for slots in (2, 3, 4):
        for mode in ("parallel", "reverse"):
            yield strips.request_for(request, mode, grid, slots, cmd), expected, True
    grid = [[255]*3, [255, 0, 255], [255]*3]
    for mode in ("parallel", "reverse"):
        yield strips.request_for(request, mode, grid, 3, commands=[]), oracle.history(grid, 1, []), True
    grid = [[9]*7, [9]+[0]*5+[9], [9]*7]
    cmd = ["open 1 5", "ask left 1 1", "close 1 5", "ask left 1 1"]
    expected = strips.history(grid, 1, 2, cmd)
    assert "round 1 0 [0, 1]\nround 1 1 [1, 0]\nround 1 2 [0, 0]" in expected
    yield (fixtures / "pair.txt").read_text().strip(), expected, True
    for source, output, _ in strips.audits(request):
        output = output.replace("round 0 0", "reject 0 unsupported\nreject 0 identity\nround 0 0")
        output = re.sub(r"^round (\d+) 0 ", r"retry \1 0 2\nround \1 0 ", output, flags=re.M)
        yield source.replace("audit", "replay"), output, False
    yield from inspection.cases(request, fixtures)
    yield "parallel 2 1 1 3\n1 2", "error 1 5 slots\n", False
    yield "reverse 2 1 1 2\n1 2\nopen 1 0", "error 3 2 row-index\n", False


def emitted(compiler, flags, here, tmp, call):
    ir = tmp / "main.vvair"
    call([compiler, "ir", here / "main.vva", *flags, "-o", ir])
    functions = []
    with ir.open() as stream:
        for line in stream:
            if line.startswith("fn "):
                current = line.split('"')[1].split("<")[0]
            if re.fullmatch(r"@\S+ par\n", line):
                functions.append((current, line.strip()))
    for symbol in ("$std::task::spawn", "$std::slice::visit_chunks"):
        assert any(name == symbol for name, _ in functions), functions
    print("paired", functions)
    return ir


def sample(exe, data, expected, tmp, same):
    # Regular files keep pipe buffering and monitor scheduling independent.
    inp, result = tmp / "load.txt", tmp / "answer.txt"
    copies = 48
    inp.write_bytes(data * copies)
    assert inp.stat().st_size <= 1048576 and len(expected)*copies < 16777216
    peak, samples = 0, 0
    with inp.open("rb") as reader, result.open("wb") as writer:
        with subprocess.Popen([exe], stdin=reader, stdout=writer) as child:
            status = Path("/proc") / str(child.pid) / "task"
            end = time.monotonic() + 90
            try:
                while child.poll() is None:
                    if time.monotonic() > end:
                        raise TimeoutError(exe)
                    try:
                        peak = max(peak, len(os.listdir(status)))
                        samples += 1
                    except FileNotFoundError:
                        break
                    time.sleep(0.0005)
                assert child.wait(timeout=3) == 0
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait()
    assert samples and peak
    same("sampling", result.read_bytes(), expected*copies)
    return peak, samples


def check(engine, compiler, flags, grants, here, tmp, call, same, request, batch, rust):
    records = list(cases(request, here / "fixtures"))
    data, expected = batch(records)
    program = emitted(compiler, flags, here, tmp, call)
    accepted = []
    # Rust exposes ordinary trace output, without the fault injections
    # and extra inspection rows. Keep the inputs, heights and routes.
    for source, output, ordinary in records:
        if ordinary:
            accepted.append((source, output, True))
        elif source.startswith(("inspect ", "replay ")):
            extra = ("reject ", "retry ", "replay ", "part ", "receive ", "work ",
                     "choices ", "barrier ")
            trace = "".join(line for line in output.splitlines(keepends=True)
                            if not line.startswith(extra))
            accepted.append(("trace " + source.split(" ", 1)[1], trace, True))
    inputs, outputs = batch(accepted)
    same("scoped Rust", call([rust], inputs), outputs)
    for width in (1, 2, 4):
        auth = [*grants, "--grant", f"threads={width}"]
        same(f"{engine} grant {width}", call([compiler, "run", program, *flags,
             "--engine", engine, *auth], data), expected)
        if engine == "native":
            binary = tmp / f"basin-{width}"
            call([compiler, "build", program, *flags, *auth, "-o", binary])
            peak, samples = sample(binary, data, expected, tmp, same)
            print("Linux tasks grant", width, "peak", peak, "samples", samples)
        print("threads", engine, width, len(records), "histories")
    print("threads complete 3/3 grants, slots 1..4, scoped Rust", len(accepted))
