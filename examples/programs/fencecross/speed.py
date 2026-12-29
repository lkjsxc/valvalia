"""Measure analysis on parsed input with a monotonic clock."""
import argparse
import platform
import subprocess
import statistics

from check import command
from oracle import workloads


def main():
    p = argparse.ArgumentParser()
    p.add_argument("engine", choices=["interpreter", "native", "rust"])
    p.add_argument("--repeat", type=int, default=1)
    args = p.parse_args()
    assert args.repeat > 0
    rows = list(workloads()) * args.repeat
    cmd = command(args.engine)
    cmd += ["timed"] if args.engine == "rust" else ["--entry", "timed", "--grant", "clock"]
    output = subprocess.check_output(cmd, text=True, timeout=300,
                                     input="".join(src + "\n" for _, src, _ in rows))
    results = {}
    for (case, src, want), line in zip(rows, output.splitlines(), strict=True):
        ns, candidates, clips, fractions, opened, got = line.split(" ", 5)
        assert got == want, (case, src, want, got)
        assert int(ns) > 0
        key = case, src.split()[0], candidates, clips, fractions, opened
        results.setdefault(key, []).append(int(ns))
    assert len(results) == 6
    print(platform.node(), platform.machine(), args.engine, "median ns over", args.repeat)
    print("map variant candidates clips axis-comparisons carried ns")
    for key, times in results.items():
        print(*key, int(statistics.median(times)))
    print(f"expected={len(rows)} completed={len(rows)} matched={len(rows)} missing=0 complete")


if __name__ == "__main__":
    main()
