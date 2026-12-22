"""Replay the 400,000-line paired-call measurement on Linux x86-64."""

from collections import defaultdict
import hashlib
import os
from pathlib import Path
import random
from statistics import median
import subprocess
import sys
import tempfile
from time import perf_counter_ns


def workload(path):
    # Reproduce the original 400-line input exactly, including its final LF.
    rng = random.Random(7)
    rows = []
    totals = defaultdict(int)
    for i in range(400):
        level = rng.choice(["INFO", "WARN", "ERROR"])
        service = rng.choice(["api", "db", "auth", "mail", "cache"])
        duration = rng.randrange(900)
        rows.append(f"{level} {service} {duration} message {i}\n")
        totals[service] += duration * 1000
    data = "".join(rows).encode() * 1000
    digest = hashlib.sha256(data).hexdigest()
    if digest != "1fc87000da6f52e245c38c72ee5b9837617208437e552cad294fd3b4f302baf6":
        raise ValueError("log generator changed")
    path.write_bytes(data)
    return "".join(f"{key} {totals[key]}\n" for key in sorted(totals)).encode()


def build(compiler, work):
    paired = Path("tests/par/log.vva")
    serial = work / "serial.vva"
    source = paired.read_text()
    for old, new in (
        (", threads: Threads", ""),
        ("threads.run(|| count(text))", "count(text)"),
        ("par { count(&text[..cut]), count(&text[cut..]) }",
         "(count(&text[..cut]), count(&text[cut..]))"),
    ):
        if source.count(old) != 1:
            raise ValueError(f"expected one occurrence of {old}")
        source = source.replace(old, new)
    serial.write_text(source)
    for program in (serial, paired):
        ir = work / program.with_suffix(".vvair").name
        subprocess.run([compiler, "ir", program, "--library-dir", "library",
                        "--no-store", "-o", ir], check=True)
        sites = [line for line in ir.read_text().splitlines() if line.endswith(" par")]
        if sites != (["@22:29 par"] if program == paired else []):
            raise ValueError(f"unexpected paired calls {sites}")
        for width in ([1, 2, 8] if program == paired else [None]):
            grants = ["--grant", f"threads={width}"] if width else []
            name = f"width-{width}" if width else "serial"
            subprocess.run([compiler, "build", ir, "--runtime-source", "library/runtime.vva",
                            "--inline-limit", "64", "--no-store", "--grant", "input",
                            "--grant", "out", *grants, "-o", work / name], check=True)
            yield name


def measure(compiler, work):
    data = work / "input"
    expected = workload(data)
    names = list(build(compiler, work))
    print("Logical CPUs", sorted(os.sched_getaffinity(0)))
    times = {name: [] for name in names}
    for trial in range(9):
        shift = trial % len(names)
        order = names[shift:] + names[:shift]
        if trial >= 5:
            order.reverse()
        for name in order:
            with data.open("rb") as stream:
                start = perf_counter_ns()
                result = subprocess.run([work / name], stdin=stream, capture_output=True,
                                        timeout=40, check=True)
                elapsed = (perf_counter_ns() - start) / 1e6
            if result.stdout != expected or result.stderr:
                raise ValueError(f"incorrect result from {name} on trial {trial}")
            if trial:
                times[name].append(elapsed)
    for name, runs in times.items():
        print(name, "ms", *(f"{t:.3f}" for t in runs), "median", f"{median(runs):.3f}")
    print("expected=36 completed=36 complete")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python3 bench/paired-log.py COMPILER")
    binary = Path(sys.argv[1]).resolve()
    os.chdir(Path(__file__).resolve().parents[1])
    Path("target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir="target", prefix="paired-log.") as directory:
        measure(binary, Path(directory))
