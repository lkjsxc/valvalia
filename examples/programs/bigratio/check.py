"""Deterministic batch oracle. Keep both sides under target for replay."""
import argparse
import os
from pathlib import Path
import random
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
WORK = ROOT / "target" / "bigratio"
BASE = 10**9
if hasattr(sys, "set_int_max_str_digits"):
    sys.set_int_max_str_digits(50000)


def limbs(x):
    parts = []
    while x:
        x, digit = divmod(x, BASE)
        parts.append(str(digit))
    return ",".join(parts) or "0"


def cases(stage):
    rng = random.Random(422030)
    values = [0, 1, BASE-1, BASE, BASE**17-1, BASE**17]
    pairs = [(a, b) for a in values for b in values]
    pairs.extend((rng.getrandbits(i), rng.getrandbits(513-i)) for i in range(0, 513, 13))
    for a, b in pairs:
        yield f"limbs {limbs(a)} {limbs(b)}", f"{limbs(a+b)} {limbs(abs(a-b))}"


def batch(engine, stage):
    WORK.mkdir(exist_ok=True, parents=True)
    tests = list(cases(stage))
    data, expected = (("".join(row[i] + "\n" for row in tests)).encode() for i in (0, 1))
    (WORK / "input.txt").write_bytes(data)
    (WORK / "expected.txt").write_bytes(expected)
    cmd = [os.environ["VALVALIA_COMPILER"], "run", str(HERE / "main.vva"),
           "--engine", engine, "--grant", "input", "--grant", "out"]
    result = subprocess.run(cmd, cwd=ROOT, input=data, stdout=subprocess.PIPE, timeout=300)
    (WORK / f"{engine}.txt").write_bytes(result.stdout)
    result.check_returncode()
    if result.stdout != expected:
        actual = result.stdout.splitlines(keepends=True)
        for i, line in enumerate(expected.splitlines(keepends=True)):
            if i >= len(actual) or line != actual[i]:
                raise ValueError((i+1, tests[i][0][:90], line[:120], actual[i:i+1][0][:120] if i < len(actual) else None))
        raise ValueError("extra output")
    print(f"{engine} through {stage} complete {len(tests)}/{len(tests)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 2), default=1)
    args = parser.parse_args()
    batch(args.engine, args.through)
