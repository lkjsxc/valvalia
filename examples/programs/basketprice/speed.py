"""Measure one engine at a time. Run from the repository root like check.py."""
import argparse
from pathlib import Path
from statistics import median
from time import perf_counter
import tempfile

from check import execute, compare, V, FLAGS, GRANTS, HERE, ROOT
from oracle import expected
from workload import workload


def timing(command, script, want, repetitions):
    times = []
    for _ in range(repetitions):
        start = perf_counter()
        result = execute(command, script)
        times.append((perf_counter() - start) * 1000)
        compare(str(command[0]), want, result)
    return median(times)


def benchmark(engine, temp, kinds, modes, batches):
    ir = temp / "shop.vvair"
    rust = temp / "rust"
    execute(["rustc", "--edition=2021", "-O", HERE / "comparison.rs", "-o", rust])
    execute([V, "ir", HERE / "main.vva", *FLAGS, "-o", ir])
    access = [*GRANTS, "--grant", "threads=1"]
    if engine == "native":
        binary = temp / "shop"
        execute([V, "build", ir, *FLAGS, *access, "-o", binary])
        cmd = [binary]
    else:
        cmd = [V, "run", ir, *FLAGS, "--engine", engine, *access]
    for kind in kinds:
        for mode in modes:
            script = workload(kind, mode, batches)
            want = expected(script)
            script = "workers serial\n" + script
            counters = [list(map(int, row.split()[2:])) for row in want.splitlines()
                        if row.startswith("stats ")]
            totals = [sum(values) for values in zip(*counters)]
            print(kind, mode, batches, "searches/states/hits/retries/sum-peaks/live",
                  *totals, flush=True)
            rust_ms = timing([rust], script, want, 7)
            run_ms = timing(cmd, script, want, 7 if engine == "native" else 1)
            print(f"{kind} {mode} {engine} {run_ms:.3f} ms rust {rust_ms:.3f} ms", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--kind", choices=["contested", "disjoint"])
    parser.add_argument("--mode", choices=["fresh", "cached"])
    parser.add_argument("--batches", type=int, default=12)
    args = parser.parse_args()
    kinds = [args.kind] if args.kind else ["contested", "disjoint"]
    modes = [args.mode] if args.mode else ["fresh", "cached"]
    (ROOT / "target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "target") as work:
        benchmark(args.engine, Path(work), kinds, modes, args.batches)


if __name__ == "__main__":
    main()
