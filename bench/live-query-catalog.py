"""Compare the same three live questions in separate compiler processes."""

import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time


QUESTIONS = (
    ("find", "--id", "Vec"),
    ("file-outline", "--id", "examples/hello.vva"),
    ("problems",),
)


def measure(binary, directory, questions=QUESTIONS, flags=()):
    directory.mkdir(exist_ok=True)
    env = dict(os.environ, XDG_CACHE_HOME=str(directory), HOME=str(directory))
    print(f"{binary} sha256={hashlib.sha256(binary.read_bytes()).hexdigest()}", flush=True)
    results = []
    for question in questions:
        command = [binary, "query", "examples/hello.vva", "--kind", *question, *flags]
        start = time.perf_counter_ns()
        result = subprocess.run(command, env=env, capture_output=True)
        elapsed = time.perf_counter_ns() - start
        digest = hashlib.sha256(result.stdout).hexdigest()
        print(
            f"{question[0]} wall_s={elapsed / 1e9:.6f} status={result.returncode} "
            f"out={len(result.stdout)} err={len(result.stderr)} sha256={digest}",
            flush=True,
        )
        if result.returncode or result.stderr or not result.stdout:
            raise SystemExit(f"failed {command!r} {result.stderr[:1000]!r}")
        results.append((result.stdout, result.stderr, result.returncode, elapsed))
    return results


def compare_modes(binary, root):
    for question in QUESTIONS:
        cache = root / question[0]
        results = []
        for mode in ("cold", "warm", "--no-store"):
            print(f"mode={mode}", flush=True)
            flags = ("--no-store",) if mode == "--no-store" else ()
            results.extend(measure(binary, cache, [question], flags))
        if any(row[:3] != results[0][:3] for row in results[1:]):
            raise SystemExit(f"changed output between modes for {question[0]}")
    print("3/3 identical stdout, stderr and exit status across all three modes")


def main():
    if len(sys.argv) != 3:
        raise SystemExit("usage: python3 bench/live-query-catalog.py BEFORE|--modes AFTER")
    modes = sys.argv[1] == "--modes"
    before, after = (Path(arg).resolve() for arg in sys.argv[1:])
    os.chdir(Path(__file__).resolve().parents[1])
    Path("target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=Path("target").resolve()) as temporary:
        if modes:
            compare_modes(after, Path(temporary))
            return
        baseline = measure(before, Path(temporary) / "before")
        candidate = measure(after, Path(temporary) / "after")
        for question, old, new in zip(QUESTIONS, baseline, candidate):
            if old[:3] != new[:3]:
                raise SystemExit(f"changed output for {question[0]}")
        print("3/3 identical stdout, stderr and exit status")
        if candidate[1][3] >= 2_000_000_000:
            raise SystemExit("second question missed the two second wall time target")


if __name__ == "__main__":
    main()
