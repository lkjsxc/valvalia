"""Exercise every slot count and inspection order independently of grants."""
import os
from pathlib import Path
import re
import subprocess
import time

from oracle import expected


def sample(executable, data, answer, work, compare):
    source, sink = work / "sample.log", work / "sample.txt"
    copies = 96
    assert data.count(b"\n") * copies <= 16384
    source.write_bytes(data * copies)
    peak = 0
    samples = 0
    with source.open("rb") as stdin, sink.open("wb") as stdout:
        with subprocess.Popen([executable], stdin=stdin, stdout=stdout) as child:
            path = Path(f"/proc/{child.pid}/task")
            deadline = time.monotonic() + 60
            try:
                while child.poll() is None:
                    try:
                        peak = max(peak, len(os.listdir(path)))
                        samples += 1
                    except FileNotFoundError:
                        break
                    if time.monotonic() > deadline:
                        raise TimeoutError("sampling native replay")
                    time.sleep(0.0002)
                child.wait(timeout=2)
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait()
    assert child.returncode == 0
    compare("sampled native", sink.read_bytes(), answer * copies)
    return peak, samples


def inspect_ir(ir):
    bodies = ir.read_text().split("\nfn ")
    for name in ["$std::task::spawn<", "$std::slice::visit_chunks<"]:
        found = [body for body in bodies if body.startswith('"' + name)]
        assert any(re.search(r"@\d+:\d+ par\n@\d+:\d+ call .*\n@\d+:\d+ call ", body)
                   for body in found), name
    print("Checked paired calls in spawn and slice visitor", flush=True)


def run_matrix(engine, work, compiler, flags, here, rust, run, compare, encode):
    ir = work / "replay.vvair"
    run([compiler, "ir", here / "main.vva", *flags, "-o", ir])
    inspect_ir(ir)
    common = ["--grant", "input", "--grant", "out"]
    logs = []
    for name in ["01", "04", "05", "06", "08", "09", "10", "13"]:
        logs.extend(p.splitlines() for p in (here / f"fixtures/{name}.log").read_text().split("\n.\n"))
    reference = expected(logs)
    base = [compiler, "run", ir, *flags, "--engine", engine, *common]
    compare("serial", run(base, encode(logs), timeout=180), reference)
    compare("encoding", run(base, b"abc\xff\n"), b"input encoding byte 4\n")
    compare("too many events", run(base, b"x\n" * 513), b"input events at 513\n")
    compare("CRLF, EOF", run(base, b"launch 4 x bg 2\r\nwhy-wait 4 1"),
            expected([["launch 4 x bg 2", "why-wait 4 1"]]))
    if engine == "native":
        compare("byte limit", run(base, b"x" * 1048576), expected([["x" * 1048576]]))
        compare("over limit", run(base, b"x" * 1048577), b"input size byte 1048577\n")
        compare("line limit", run(base, b".\n" * 16385),
                b"unwaited\n.\n" * 16384 + b"input lines at 16385\n")
        compare("event limit", run(base, b"x\n" * 512), expected([["x"] * 512]))
    print("Input boundary checks passed", flush=True)
    groups = [[f"@{slot}{direction}", *log] for slot in range(1, 5)
              for direction in ["", "r"] for log in logs]
    data = encode(groups)
    golden = reference * 8
    compare("Rust scoped", run([rust], data), golden)
    for grant in (1, 2, 4):
        authority = ["--grant", f"threads={grant}"]
        output = run(base + authority, data, timeout=420)
        compare(f"{engine} {grant} threads", output, golden)
        print(f"{engine} grant {grant}, slots 1..4 both orders, {len(groups)} logs, "
              f"{len(output)} bytes match serial and Rust scoped", flush=True)
        if engine == "native":
            exe = work / f"native-{grant}"
            run([compiler, "build", ir, *flags, *common, *authority, "-o", exe])
            log = logs[-1]
            for slots in (2, 4):
                sample_data = encode([[f"@{slots}r", *log]])
                peak, count = sample(exe, sample_data, expected([log]), work, compare)
                print(f"grant {grant}, slots {slots}, Linux peak tasks {peak} ({count} samples)",
                      flush=True)
