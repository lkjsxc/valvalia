"""Exercise both endpoint orders. Observe native workers on our own child."""
from pathlib import Path
import subprocess
import time

import delivery


def observed(binary, work, script, schedule):
    # The program cannot observe its worker count. Sample the child from
    # the harness instead. File-backed I/O keeps a full pipe from hiding
    # the join. Retrying here would obscure an unobserved launch.
    source = work / "rounds.sw"
    source.write_text(script)
    result = work / "rounds.txt"
    with source.open("rb") as stdin, result.open("wb") as stdout:
        with subprocess.Popen([binary], stdin=stdin, stdout=stdout) as process:
            tasks = Path("/proc") / str(process.pid) / "task"
            deadline = time.monotonic() + 35
            peak = 0
            try:
                while process.poll() is None:
                    if time.monotonic() > deadline:
                        raise SystemExit("native parallel run timed out")
                    try:
                        peak = max(peak, len(list(tasks.iterdir())))
                    except FileNotFoundError:
                        break
                    if peak >= 2:
                        break
                    time.sleep(0.0001)
                if process.wait(timeout=max(0.1, deadline - time.monotonic())):
                    raise SystemExit("native parallel run failed")
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
    if peak < 2:
        raise SystemExit(f"{schedule}: no native worker observed")
    print(f"{schedule}: native worker observed ({peak} tasks)", flush=True)
    return result.read_text()


def check(folder, work, compiler, engine, serial, compare):
    files = sorted((folder / "fixtures").glob("10-*.sw"))
    if len(files) != 6:
        raise SystemExit("expected six mixed fault scripts")
    commands = "".join(path.read_text() for path in files)
    reference = "".join(path.with_suffix(".txt").read_text() for path in files)
    if not serial.endswith(reference):
        raise SystemExit("serial trace does not contain threaded cases")
    grants = ["--grant", "input", "--grant", "out", "--grant", "threads=2"]
    binary = work / "pair"
    source = folder / "main.vva"
    if engine == "native":
        subprocess.run([compiler, "build", source, *grants, "-o", binary],
                       check=True, timeout=50)
        check_errors(binary, compare)
    for order in ("AB", "BA"):
        script = f"schedule {order}\n{commands}"
        if engine == "native":
            output = observed(binary, work, script, order)
        else:
            output = subprocess.check_output(
                [compiler, "run", source, "--engine", engine, *grants],
                input=script, text=True, timeout=60)
        delivery.verify(commands, output)
        delivery.arrivals(output)
        compare(order, reference, output)
        print(f"{engine} {order} matches serial, six traces PASS", flush=True)


def check_errors(binary, compare):
    cases = [
        (b"\xff", "error invalid UTF-8"),
        (b"open A\nhex B 000x", "error line 2 invalid hex digit at 4"),
        (b"hex B 0", "error line 1 odd number of hex digits"),
        (b"schedule AC", "error line 1 invalid command"),
        (b"delay A 0 1", "error line 1 value outside limits"),
        (b"window B 65536", "error line 1 value outside limits"),
        (b"tick 100001", "error line 1 value outside limits"),
        (b"send A " + b"x" * 65536, "error line 1 send queue full"),
        (b"close B\nsend B late", "state 0 B draining\nerror line 2 write after close"),
    ]
    for script, expected in cases:
        output = subprocess.check_output([binary], input=script, timeout=5)
        compare("invalid command", expected + "\n", output.decode())
    print(f"{len(cases)} input errors PASS", flush=True)
