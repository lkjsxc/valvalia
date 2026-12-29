"""Scoped delivery matrix and a separate Linux sampling run."""
import os
from pathlib import Path
import re
import subprocess
import time

import oracle


def sample(binary, data, expected, work, width):
    # Use regular files for both streams so a full pipe cannot stall
    # the child while the sampler polls the live Linux task directory.
    stream = work / "sample.in"
    capture = work / "sample.out"
    repetitions = 20
    stream.write_bytes(data * repetitions)
    proc_peak = 0
    task_peak = 0
    over = 0
    observations = 0
    with stream.open("rb") as source, capture.open("wb") as output:
        with subprocess.Popen([binary], stdin=source, stdout=output) as proc:
            end = time.monotonic() + 30
            try:
                while proc.poll() is None:
                    if time.monotonic() > end:
                        raise TimeoutError("native sampler")
                    # A kernel task can still be visible during exit after
                    # the worker has signalled completion. Keep the counts
                    # and excess samples, separately from output checks.
                    base = Path("/proc") / str(proc.pid)
                    try:
                        status = (base / "status").read_text().splitlines()
                        count = len(os.listdir(base / "task"))
                    except (FileNotFoundError, ProcessLookupError):
                        break
                    threads = next(int(row.split()[1]) for row in status
                                   if row.startswith("Threads:"))
                    observations += 1
                    proc_peak = max(proc_peak, threads)
                    task_peak = max(task_peak, count)
                    over += threads > width
                    time.sleep(0.0002)
            finally:
                if proc.poll() is None:
                    try:
                        proc.wait(timeout=0.5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
    assert proc.returncode == 0
    assert capture.read_bytes() == expected * repetitions
    assert proc_peak >= 1 and task_peak >= 1
    print(f"native grant {width} peak Threads {proc_peak}, peak tasks {task_peak}, "
          f"{over}/{observations} Threads samples above grant", flush=True)
    if width == 1:
        assert proc_peak == task_peak == 1


def matrix(engine, run, compare, compiler, flags, grants, rust, work, here):
    records = list(oracle.concurrent()) + list(oracle.parallel_file())
    assert len(records) == 30
    data = "".join(line + "\n" for line, _ in records).encode()
    expected = "".join(want + ".\n" for _, want in records).encode()
    (work / "thread.in").write_bytes(data)
    (work / "thread.out").write_bytes(expected)
    compare("rust-parallel", run([rust], data), expected, records)
    ir = work / "spottrack.vvair"
    run([compiler, "ir", here / "main.vva", *flags, "-o", ir])
    source = ir.read_text()
    bodies = re.split(r"^fn ", source, flags=re.M)[1:]
    for name in ("task::spawn", "slice::visit_chunks"):
        matches = [body for body in bodies if body.startswith(f'"$std::{name}<')
                   and re.search(r"^@[^ ]+ par$", body, re.M)]
        assert len(matches) >= 2, name
        print(f"{len(matches)} paired {name} bodies in emitted IR", flush=True)
    for width in (1, 2, 4):
        settings = [*flags, *grants, "--grant", f"threads={width}"]
        cmd = [compiler, "run", ir, *settings, "--engine", engine]
        compare(f"{engine}-{width}", run(cmd, data), expected, records)
        print(f"{engine} grant {width} matches {len(records)} complete serial reports", flush=True)
        if engine == "native":
            binary = work / f"sample-{width}"
            run([compiler, "build", ir, *settings, "-o", binary])
            sample(binary, data, expected, work, width)
