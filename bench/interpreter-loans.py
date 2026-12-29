"""Compare held text slices with scalar lengths using the same checked IR per pair."""

import argparse
from hashlib import sha256
from pathlib import Path
import platform
import resource
from statistics import median
import subprocess
import tempfile
import time


SOURCES = Path(__file__).with_suffix("")
SIZES = (32, 64, 128, 192, 256)


def flags(compiler):
    return ["--no-store", "--library-dir", compiler.parent / "library"]


def inputs(compiler, directory, timeout):
    for shape in ("held", "owned"):
        template = (SOURCES / f"{shape}.vva").read_text()
        if template.count("..32") != 2:
            raise ValueError("expected one range to build the source and one to scan it")
        for n in SIZES:
            source = directory / f"{shape}{n}.vva"
            source.write_text(template.replace("..32", f"..{n}"))
            ir = source.with_suffix(".vvair")
            subprocess.run([compiler, "ir", source, *flags(compiler), "-o", ir],
                           check=True, stdin=subprocess.DEVNULL, timeout=timeout)
            if n >= 128:
                yield source, n
            yield ir, n


def observe(compiler, path, engine, expected, timeout):
    cmd = [compiler, "run", path, "--engine", engine, *flags(compiler)]
    user = resource.getrusage(resource.RUSAGE_CHILDREN).ru_utime
    start = time.monotonic_ns()
    run = subprocess.run(cmd, capture_output=True, stdin=subprocess.DEVNULL, timeout=timeout)
    elapsed = time.monotonic_ns() - start
    cpu = int((resource.getrusage(resource.RUSAGE_CHILDREN).ru_utime - user) * 1e9)
    if run.returncode or run.stderr or run.stdout != f"{expected}\n".encode():
        raise RuntimeError(f"{cmd} returned {run}")
    return elapsed, cpu


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--timeout", type=int, default=300, help="seconds per process")
    args = parser.parse_args()
    versions = [p.resolve() for p in (args.baseline, args.candidate)]
    print("host", platform.node(), time.strftime("%FT%TZ", time.gmtime()))
    for exe in versions:
        print("compiler", exe, sha256(exe.read_bytes()).hexdigest())
    total = 2 * (len(SIZES) + sum(n >= 128 for n in SIZES)) * 7
    done = 0
    success = False
    try:
        Path("target").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir="target") as work:
            for path, n in inputs(versions[0], Path(work), args.timeout):
                print("case", path.name, sha256(path.read_bytes()).hexdigest())
                print("native", path.name, n, *observe(versions[1], path, "native", n, args.timeout))
                done += 1
                samples = [[], []]
                for r, order in enumerate(((0, 1), (1, 0), (0, 1))):
                    for i in order:
                        times = observe(versions[i], path, "interpreter", n, args.timeout)
                        print("trial", path.name, n, r, i, *times)
                        samples[i].append(times)
                        done += 1
                for i, metric in enumerate(("wall", "user")):
                    a, b = (median(pair[i] for pair in group) for group in samples)
                    print("median", path.name, metric, a, b, f"{a/b:.4f}")
        if done != total:
            raise RuntimeError("incomplete sample set")
        success = True
    finally:
        print(f"expected={total} completed={done} results={done}",
              "complete" if success else "failed, see diagnostic")


if __name__ == "__main__":
    main()
