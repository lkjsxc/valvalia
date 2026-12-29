"""Cumulative comparisons. The test data is a batch of independent lines."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
V = Path(os.environ["VALVALIA_COMPILER"]).resolve()
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]
GRANTS = ["--grant", "input", "--grant", "out"]
STAGES = 3


def execute(cmd, data="", timeout=180):
    result = subprocess.run(cmd, input=data, capture_output=True, text=True,
                            cwd=ROOT, timeout=timeout)
    if result.returncode:
        raise RuntimeError(f"{cmd} exited {result.returncode}\n{result.stderr}\n{result.stdout[:400]}")
    return result.stdout


def compare(label, actual, cases):
    lines = actual.splitlines()
    if len(lines) != len(cases):
        raise AssertionError(f"{label} returned {len(lines)} lines, expected {len(cases)}")
    for (query, wanted), got in zip(cases, lines):
        if got != wanted:
            raise AssertionError(f"{label} {query}\nexpected {wanted}\nreceived {got}")


def fixture(name):
    lines = (HERE / (name + ".txt")).read_text().splitlines()
    expected = (HERE / (name + ".out")).read_text().splitlines()
    return list(zip(lines, expected, strict=True))


def batch(cases):
    return "".join(query + "\n" for query, _ in cases)


def check(engine, stage, work):
    cases = fixture("stock")
    rust = work / "witness"
    execute(["rustc", "--edition=2021", "-O", HERE / "witness.rs", "-o", rust])
    compare("Rust", execute([rust], batch(cases)), cases)
    if stage >= 2:
        cases.extend(fixture("cut"))
    if stage >= 3:
        cases.extend(fixture("replay"))
    cmd = [V, "run", HERE / "main.vva", *FLAGS, "--engine", engine, *GRANTS]
    compare(engine, execute(cmd, batch(cases)), cases)
    return len(cases)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("engine", choices=["interpreter", "native"])
    p.add_argument("--through", type=int, choices=range(1, STAGES + 1), default=STAGES)
    args = p.parse_args()
    target = ROOT / "target"
    target.mkdir(exist_ok=True)
    start = time.monotonic()
    try:
        with tempfile.TemporaryDirectory(dir=target) as d:
            count = check(args.engine, args.through, Path(d))
    except Exception as e:
        print(f"{args.engine} expected={args.through} stages completed=0 batches failed {e}")
        raise
    print(f"{args.engine} expected={args.through} stages completed={args.through} "
          f"results={count} complete {time.monotonic() - start:.3f}s")
