"""Compare complete batches. Run from the repository root."""
import argparse
import os
from pathlib import Path
import subprocess
import time
import oracle

HERE = Path(__file__).resolve().parent
FIX = HERE / "fixtures"
WORK = Path("target/bookletrun")
V = Path(os.environ["VALVALIA_COMPILER"]).resolve()
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]
GRANTS = ["--grant", "input", "--grant", "out"]


def run(cmd, data=b""):
    r = subprocess.run(cmd, input=data, stdout=subprocess.PIPE, timeout=180)
    r.check_returncode()
    return r.stdout


def compare(label, expected, got):
    if got != expected:
        (WORK / "expected").write_bytes(expected)
        (WORK / "actual").write_bytes(got)
        a, b = expected.splitlines(), got.splitlines()
        i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
        raise AssertionError(f"{label} row {i+1} expected {a[i:i+1]} got {b[i:i+1]}")


def check(engine, stage):
    start = time.monotonic()
    WORK.mkdir(parents=True, exist_ok=True)
    rust = WORK / "reference"
    run(["rustc", "--edition=2021", "-O", HERE / "reference.rs", "-o", rust])
    jobs = (FIX / "job.in").read_bytes()
    headers = (FIX / "job.out").read_bytes()
    compare("Rust headers", headers, run([rust], jobs))
    data, expected = jobs, headers
    if stage >= 2:
        batch, result = oracle.boundaries()
        data += batch
        expected += result
    if stage >= 3:
        batch, result = oracle.folds()
        data += batch
        expected += result
    cmd = [V, "run", HERE / "main.vva", *FLAGS, "--engine", engine, *GRANTS]
    compare(engine, expected, run(cmd, data))
    n = len(data.splitlines())
    print(f"{engine} through {stage} complete {n}/{n} jobs, {len(expected)} bytes, "
          f"{time.monotonic()-start:.3f}s")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("engine", choices=["interpreter", "native"])
    p.add_argument("--through", type=int, required=True, choices=range(1, 4))
    args = p.parse_args()
    check(args.engine, args.through)
