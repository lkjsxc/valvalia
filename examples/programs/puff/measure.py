"""Matched elapsed time for the stdin driver, including process start and I/O."""
import json
import os
from pathlib import Path
import platform
from statistics import median
import sys

from check import Checks, artifacts, commands, compare, invocations, run
from corpus import corpus, digest, require, upstream

SUBSET = ("wrong-distance", "default/nibbles", "window", "max-stored",
          "tests/fixtures/real_programs_levenshtein.output.gz", "zeros.raw")
# Each route runs twice in each position. Pair each order with its reverse.
ORDERS = (("C", "native", "interpreter"), ("interpreter", "native", "C"),
          ("native", "interpreter", "C"), ("C", "interpreter", "native"),
          ("interpreter", "C", "native"), ("native", "C", "interpreter"))


def statistics(times):
    require(len(times) == len(ORDERS), "incomplete timing samples")
    middle = median(times)
    mad = median(abs(t - middle) for t in times)
    return dict(samples_ns=times, median_ns=middle, mad_ns=mad,
                min_ns=min(times), max_ns=max(times))


def measure(inputs, build, checks):
    receipt = (build / "comparison.json").read_bytes()
    proof = json.loads(receipt)
    require(proof["expected"] == proof["completed"] > 0, "incomplete comparison")
    require(artifacts(build) == proof["artifacts"], "recheck the changed artifacts")
    routes = commands(build)
    records = {row["name"]: row for row in proof["cli"]}
    requests = {name: (args, data) for name, args, data in invocations(corpus(upstream(inputs)))}
    host = platform.node()
    cpus = sorted(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None
    info = dict(host=host, platform=platform.platform(), cpus=cpus, orders=ORDERS,
                comparison=digest(receipt), results={})
    print(f"Host {host}, CPUs {cpus}. Elapsed ms, median, MAD and range.", flush=True)

    for name in SUBSET:
        args, data = requests[name]
        record = records[name]
        require(record["args"] == args and record["input"] == digest(data),
                f"{name}: input changed")
        samples = {route: [] for route in routes}
        reference = None
        for index, order in enumerate((ORDERS[0], *ORDERS)):
            for route in order:
                answer, elapsed = run(routes[route] + args, data)
                if reference is None:  # Untimed C warmup
                    code, out, err = answer
                    require(code == record["status"] == 0 and digest(out) == record["output"]
                            and digest(err) == record["stderr"], f"{name}: C answer changed")
                    reference = answer
                compare(f"{name} round {index} {route}", answer, reference)
                if index:
                    samples[route].append(elapsed)
                    checks.done += 1

        info["results"][name] = {route: statistics(times) for route, times in samples.items()}
        print(f"{name} {len(data)} bytes in, {len(reference[1])} out")
        for route, row in info["results"][name].items():
            print(f"  {route:11} {row['median_ns']/1e6:10.3f} {row['mad_ns']/1e6:9.3f} "
                  f"[{row['min_ns']/1e6:.3f}, {row['max_ns']/1e6:.3f}]", flush=True)

    require(artifacts(build) == proof["artifacts"], "artifacts changed during timing")
    require(checks.done == checks.expected, "incomplete timings")
    info.update(expected=checks.expected, completed=checks.done)
    report = json.dumps(info, sort_keys=True, indent=2) + "\n"
    (build / "measurements.json").write_text(report)
    print(f"measurements SHA-256 {digest(report.encode())}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: python3 measure.py EXTERNAL_DIRECTORY BUILD")
    build_dir = Path(sys.argv[2]).resolve()
    (build_dir / "measurements.json").unlink(missing_ok=True)
    with Checks("timed commands", len(SUBSET) * len(ORDERS) * 3) as checks:
        measure(Path(sys.argv[1]), build_dir, checks)
