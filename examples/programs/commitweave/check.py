"""Cumulative, byte-exact Commit Weave checks. Run from the repository root."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent
COMPILER = os.environ["VALVALIA_COMPILER"]


def sha(data):
    return hashlib.sha1(data).hexdigest()


def digest_cases():
    commands, answers = [], []
    for size in [0, 3, 55, 56, 63, 64, 65, 119, 120, 257]:
        data = bytes(33 + i % 93 for i in range(size))
        commands.append(b"splits " + data + b"\n")
        answers.extend(f"{i} {sha(data)}\n".encode() for i in range(size + 1))
    return b"".join(commands), b"".join(answers)


def compare(label, got, expected):
    if got != expected:
        n = next((i for i, (a, b) in enumerate(zip(got, expected)) if a != b),
                 min(len(got), len(expected)))
        raise AssertionError(f"{label} at byte {n}: got {got[n:n+100]!r}, expected {expected[n:n+100]!r}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 2), required=True)
    args = parser.parse_args()
    start = time.monotonic()
    Path("target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir="target") as tmp:
        work = Path(tmp)
        script, expected = digest_cases()
        (work / "expected").write_bytes(expected)
        cmd = [COMPILER, "run", HERE / "main.vva", "--engine", args.engine,
               "--grant", "input", "--grant", "out"]
        got = subprocess.run(cmd, input=script, stdout=subprocess.PIPE, check=True,
                             timeout=120).stdout
        compare("trace", got, (work / "expected").read_bytes())
        print(f"PASS {args.engine} through {args.through}, {len(got.splitlines())} lines, "
              f"{time.monotonic() - start:.3f}s")


if __name__ == "__main__":
    main()
