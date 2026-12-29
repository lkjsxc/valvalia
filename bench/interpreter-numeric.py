"""Time four numeric scans and a repeated retain on identical IR for each compiler."""

import argparse
from hashlib import sha256
from pathlib import Path
import platform
import re
from statistics import median
import subprocess
import tempfile
import time


SOURCES = Path(__file__).with_suffix("")
# Dynamic steps, output including the interval in ns, intervals per process.
CASES = {
    "upload": (2862, r"scan 2385 (\d+)", 1),
    "chain": (1104, r"46 proposals in (\d+) ns", 1),
    "shortcut": (10400, r"10400 8000 (\d+)", 3),
    "map": (2304, r"1128 (\d+)", 1),
    "shared": (1024, r"6144 (\d+)", 1),
}


def flags(exe):
    return ["--no-store", "--library-dir", exe.parent / "library"]


def run(exe, engine, ir, timeout):
    name = ir.stem
    grants = ("out", "timer") if name == "shortcut" else ("clock", "out")
    cmd = [exe, "run", ir, *flags(exe), "--engine", engine, "--grant", grants[0], "--grant", grants[1]]
    result = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout, check=True)
    _, pattern, count = CASES[name]
    rows = result.stdout.decode().splitlines()
    if result.stderr or not result.stdout.endswith(b"\n") or len(rows) != count:
        raise RuntimeError(f"unexpected program output {result}")
    values = []
    for row in rows:
        match = re.fullmatch(pattern, row)
        if not match or int(match[1]) == 0:
            raise RuntimeError(f"{name} unexpected answer {row!r}")
        values.append(int(match[1]))
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--timeout", type=float, default=300, help="seconds per process")
    args = parser.parse_args()
    compilers = [args.baseline.resolve(), args.candidate.resolve()]
    versions = [(exe, engine) for engine in ("interpreter", "native") for exe in compilers]
    rounds = 7
    expected = rounds * len(versions) * sum(info[2] for info in CASES.values())
    done = 0
    success = False
    try:
        print("host", platform.node(), time.strftime("%FT%TZ", time.gmtime()))
        for exe in compilers:
            print("compiler", exe, sha256(exe.read_bytes()).hexdigest())
        Path("target").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir="target") as directory:
            for name, (steps, _, _) in CASES.items():
                source = SOURCES / f"{name}.vva"
                ir = Path(directory) / f"{name}.vvair"
                subprocess.run([compilers[0], "ir", source, *flags(compilers[0]), "-o", ir],
                               stdin=subprocess.DEVNULL, timeout=args.timeout, check=True)
                print("input", name, steps, sha256(ir.read_bytes()).hexdigest())
                samples = [[] for _ in versions]
                for r in range(rounds):
                    for i in ((0, 1, 2, 3) if r % 2 == 0 else (3, 2, 1, 0)):
                        exe, engine = versions[i]
                        values = run(exe, engine, ir, args.timeout)
                        print("trial", name, r, i, engine, *values)
                        samples[i].append(median(values))
                        done += len(values)
                for i, series in enumerate(samples):
                    ns = median(series)
                    before = median(samples[i // 2 * 2])
                    print("median", name, i, versions[i][1], ns, "ns/step", round(ns / steps, 3),
                          "speedup", round(before / ns, 4))
        if done != expected:
            raise RuntimeError("incomplete sample set")
        success = True
    finally:
        print(f"expected={expected} completed={done} results={done}",
              "complete" if success else "failed, see diagnostic")


if __name__ == "__main__":
    main()
