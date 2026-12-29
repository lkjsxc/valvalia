"""Exercise actual scoped calls, including the owner path after a rejected join."""
import os
from pathlib import Path
import re
import subprocess
import time


def paired(ir):
    # Function numbers in valvalia IR are zero-based declaration ordinals.
    # Follow the two owners through update and spawn. A par inside a slice
    # helper alone cannot establish that the two-slot branch uses update.
    functions = []
    for line in ir.read_text().splitlines():
        if line.startswith('fn "'):
            functions.append((line.split('"')[1], []))
        elif functions and line.startswith('@'):
            functions[-1][1].append(line.split()[1:])

    def callee(body, prefix):
        targets = [int(op[2]) for op in body if op[0] == "call"]
        [index] = [i for i in targets if functions[i][0].startswith(prefix)]
        return functions[index][1]

    for name in ("workers::pair", "workers::final_pair"):
        [owner] = [body for symbol, body in functions if symbol == name]
        update = callee(owner, "$std::task::update<")
        spawn = callee(update, "$std::task::spawn<")
        callee(update, "$std::task::join$")
        [i] = [n for n, op in enumerate(spawn) if op == ["par"]]
        assert [op[0] for op in spawn[i + 1:i + 3]] == ["call", "call"]
        for op in spawn[i + 1:i + 3]:
            assert functions[int(op[2])][0].startswith("$std::task::run<")
    print("Paired calls through update and spawn, with join, in both worker paths", flush=True)


def records(inputs, preview, retries):
    for width in range(1, 5):
        for case, rows, roots in inputs("groups"):
            yield f"groups:{width}|{case}", preview(rows, roots)
        for case, rows, roots in inputs("split"):
            yield f"split:{width}|{case}", preview(rows, roots)
        for request, answer in retries():
            request = re.sub(r"^([a-z]+):[1-4]", rf"\g<1>:{width}", request)
            yield request, answer
        yield f"groups:{width}|t:A,p:cascade:B|A", "error 1 1 missing-target"
        yield f"split:{width}|t:A|A,A", "error 0 2 duplicate-root"
    yield "groups:0|t:A|A", "error 0 0 slots"
    yield "split:5|t:A|A", "error 0 0 slots"


def sample(binary, grant, slots, line, expected, out, compare):
    repetitions = 512
    sample_in, sample_out = out / "sample.input", out / "sample.actual"
    sample_in.write_bytes((f"jobs:split:{slots}|{line}\n" * repetitions).encode())
    wanted = ((expected + "\n.\n") * repetitions).encode()
    peak = status_peak = samples = 0
    with sample_in.open("rb") as src, sample_out.open("wb") as dst:
        with subprocess.Popen([binary], stdin=src, stdout=dst) as child:
            tasks = Path(f"/proc/{child.pid}/task")
            deadline = time.monotonic() + 60
            try:
                while child.poll() is None:
                    if time.monotonic() > deadline:
                        raise TimeoutError(binary)
                    try:
                        # Directory iteration and the kernel's status field
                        # sample different instants during rapid thread churn.
                        peak = max(peak, len(os.listdir(tasks)))
                        status = (tasks.parent / "status").read_text()
                        count = re.search(r"^Threads:\s+(\d+)$", status, re.MULTILINE)
                        if count:
                            status_peak = max(status_peak, int(count[1]))
                        samples += 1
                    except (FileNotFoundError, ProcessLookupError):
                        break
                    time.sleep(0.0002)
                assert child.wait(timeout=2) == 0
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait()
    compare("native repeated", sample_out.read_bytes(), wanted)
    assert samples and peak and status_peak
    print(f"Native grant={grant} slots={slots} repeats={repetitions} "
          f"peak Linux tasks={peak} peak Threads={status_peak} samples={samples}", flush=True)


def check(engine, compiler, flags, grants, main, out, rust, run, compare, inputs, preview, retries):
    examples = list(records(inputs, preview, retries))
    requests = "".join(line + "\n" for line, _ in examples).encode()
    expected = "".join(answer + "\n.\n" for _, answer in examples).encode()
    jobs = b"".join((prefix + line + "\n").encode()
                    for prefix in ("jobs:", "reverse:") for line, _ in examples)
    jobs += b"jobs:preview|t:A|A\nreverse:validate|t:B|B\n"
    errors = b"error 0 0 mode\n.\n" * 2
    (out / "threads.input").write_bytes(requests + jobs)
    (out / "threads.expected").write_bytes(expected * 3 + errors)
    compare("Rust workers", run([rust], requests + jobs), expected * 3 + errors)
    ir = out / "workers.vvair"
    run([compiler, "ir", main, *flags, "-o", ir])
    paired(ir)
    command = [compiler, "run", ir, *flags, "--engine", engine, *grants]
    serial = run([*command, "--grant", "threads=1"], requests, timeout=600)
    compare(f"{engine} serial", serial, expected)
    for grant in (1, 2, 4):
        rights = ["--grant", f"threads={grant}"]
        results = run([*command, *rights], jobs, timeout=900)
        (out / f"{engine}.{grant}.actual").write_bytes(results)
        compare(f"{engine} grant={grant}", results, serial * 2 + errors)
        print(f"{engine} grant={grant}, slots 1 through 4, "
              f"{2 * len(examples) + 2} replies match both delivery orders", flush=True)
        if engine == "native":
            binary = out / f"workers-{grant}"
            run([compiler, "build", ir, *flags, *grants, *rights, "-o", binary])
            case, rows, roots = next(inputs("split"))
            for width in (2, 4):
                sample(binary, grant, width, case, preview(rows, roots), out, compare)
    print(f"PASS threads {engine}, {len(examples)} serial requests and three grants", flush=True)
