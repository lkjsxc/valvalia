"""Run from the repository with VALVALIA_COMPILER set to the selected binary."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile
from itertools import zip_longest

from oracle import expected

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
TARGET = ROOT / "target" / "jobcontrol"
V = Path(os.environ["VALVALIA_COMPILER"])
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]


def run(args, data=b"", timeout=40):
    process = subprocess.run(args, input=data, stdout=subprocess.PIPE, timeout=timeout, cwd=ROOT)
    process.check_returncode()
    return process.stdout


def compare(who, actual, answer):
    if actual == answer:
        return
    for i, (a, b) in enumerate(zip_longest(actual.splitlines(True), answer.splitlines(True)), 1):
        if a != b:
            raise AssertionError(f"{who} row {i}: got {a!r}, expected {b!r}")


def cases(n):
    for path in sorted((HERE / "fixtures").glob("*.log")):
        if int(path.stem) <= n:
            for part in path.read_text().split("\n.\n"):
                yield part.splitlines()
    yield ["x" * 257, "launch 1 ok bg 9"]


def encode(logs):
    return "".join("\n".join(lines) + "\n.\n" for lines in logs).encode()


def check(engine, n, work):
    logs = list(cases(n))
    data = encode(logs)
    golden = work / "expected.txt"
    golden.write_bytes(expected(logs))
    answer = golden.read_bytes()
    rust = work / "rust"
    run(["rustc", "--edition=2021", HERE / "model.rs", "-o", rust])
    compare("Rust", run([rust], data), answer)
    command = [V, "run", HERE / "main.vva", *FLAGS, "--engine", engine,
               "--grant", "input", "--grant", "out"]
    compare(engine, run(command, data), answer)
    print(f"PASS {engine} through {n}, Rust + Python, {len(logs)} logs, "
          f"{sum(map(len, logs))} events, {len(answer)} bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 14), required=True)
    options = parser.parse_args()
    TARGET.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=TARGET) as tmp:
        check(options.engine, options.through, Path(tmp))
