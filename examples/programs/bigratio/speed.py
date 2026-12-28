"""Matched arithmetic timings. Verify every timed result before reporting."""
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys

from constants import references

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
WORK = ROOT / "target" / "bigratio"
RUSTC = os.environ.get("RUSTC") or shutil.which("rustc") or str(Path.home()/".cargo/bin/rustc")


def measure(engine):
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(50000)
    WORK.mkdir(exist_ok=True, parents=True)
    rng = random.Random(498)
    a, b, c = [rng.randrange(10**(k-1), 10**k) for k in (4000, 4000, 2000)]
    data = f"{a} {b} {c}\n".encode()
    q, r = divmod(a, c)
    expected = f"{a*b}\n{q}\n{r}\n{references(2000)['pi']}\n".encode()
    (WORK / "speed-expected.txt").write_bytes(expected)
    if engine == "rust":
        exe = WORK / "speed"
        subprocess.run([RUSTC, "--edition=2021", "-O", str(HERE/"speed.rs"),
                        "-o", str(exe)], timeout=40, check=True)
        cmd = [str(exe)]
    else:
        cmd = [os.environ["VALVALIA_COMPILER"], "run", str(HERE/"speed.vva"),
               "--engine", engine, "--grant", "input", "--grant", "out", "--grant", "clock"]
    raw = subprocess.check_output(cmd, input=data, cwd=ROOT, timeout=240)
    first, output = raw.split(b"\n", 1)
    if output != expected:
        raise ValueError(f"{engine} speed output differs")
    times = list(map(int, first.split()))
    if len(times) != 3 or min(times) <= 0:
        raise ValueError(first)
    print(engine, "complete 3/3 ns mul div pi", *times, flush=True)
    return times


if __name__ == "__main__":
    measure(sys.argv[1])
