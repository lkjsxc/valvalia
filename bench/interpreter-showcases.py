"""Compare two compilers on pinned showcase IR. See interpreter-showcases.md."""

import argparse
from collections import defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import resource
import runpy
from statistics import median
import subprocess
import sys
import tempfile
import time


TARGET = Path("target").resolve()
PROGRAMS = TARGET / "examples/programs"
INPUTS = TARGET / "input"
NAMES = ("logmerge", "rollbackduel", "patchcover")


def workloads():
    sys.path.insert(0, str(PROGRAMS / "logmerge"))
    merge = runpy.run_path(str(PROGRAMS / "logmerge/speed.py"))
    duel = runpy.run_path(str(PROGRAMS / "rollbackduel/timings.py"))
    patch = runpy.run_path(str(PROGRAMS / "patchcover/speed.py"))
    for (mode, k, method), data, answer, peak, offers in merge["workloads"](80):
        yield "logmerge", f"{mode}-{k}-{method}", data, (answer, peak, offers)
    for mode, schedule in duel["trials"]():
        data = f"bench {mode} {schedule}\n".encode()
        expected = duel["expected"](mode, schedule).encode()
        yield "rollbackduel", f"{mode}-{schedule}", data, expected
    yield "patchcover", "four", b"", patch["answers"]().encode()


def verify(name, output, expected):
    clocks = {}
    if name == "logmerge":
        body, tail = output.rsplit(b"work ", 1)
        counters, end = tail.split(b"\n", 1)
        comparisons, offered, returned, copied, queued = map(int, counters.split())
        rows, peak, offers = expected
        assert body + end == rows and comparisons > 0
        assert offered == offers and offered - returned == (320 if offers else 0)
        assert copied == 2520 and queued == peak
        # Compare the exact work counters with native execution as well.
    elif name == "patchcover":
        lines = []
        for line in output.splitlines():
            record, ns = line.rsplit(b" ", 1)
            assert int(ns) > 0
            clocks["-".join(record.decode().split()[:2])] = int(ns)
            lines.append(record + b"\n")
        assert len(clocks) == 4
        output = b"".join(lines)
        assert output == expected
    else:
        assert output == expected
    return output, clocks


def command(compiler, name, verb):
    grant = "clock" if name == "patchcover" else "input"
    return [compiler, verb, INPUTS / f"{name}.vvair", "--no-store",
            "--library-dir", compiler.parent / "library", "--grant", grant, "--grant", "out"]


def timed(argv, data, timeout):
    start = time.perf_counter_ns()
    before = resource.getrusage(resource.RUSAGE_CHILDREN).ru_utime
    result = subprocess.run(argv, input=data, stdout=subprocess.PIPE, timeout=timeout, check=True)
    user = resource.getrusage(resource.RUSAGE_CHILDREN).ru_utime - before
    return result.stdout, time.perf_counter_ns() - start, round(user * 1e9)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--timeout", type=float, default=360, help="seconds per process")
    args = parser.parse_args()
    if not __debug__:
        parser.error("comparison requires Python assertions")
    compilers = {"baseline": args.baseline.resolve(), "candidate": args.candidate.resolve()}
    old, new = compilers
    candidate = compilers[new]
    os.environ["VALVALIA_COMPILER"] = str(candidate)
    print("host", platform.node(), "time", time.strftime("%FT%TZ", time.gmtime()),
          "before", old, "after", new)
    done = 0
    total = [0, 0]
    try:
        with tempfile.TemporaryDirectory(dir=TARGET) as work:
            for tag, path in compilers.items():
                print(tag, sha256(path.read_bytes()).hexdigest(), path.stat().st_size)
            for name in NAMES:
                path = INPUTS / f"{name}.vvair"
                print(name, sha256(path.read_bytes()).hexdigest(), path.stat().st_size)
                argv = command(candidate, name, "build") + ["-o", Path(work) / name]
                subprocess.run(argv, check=True, timeout=args.timeout, stdout=subprocess.PIPE)
            cases = list(workloads())
            assert len(cases) == 15
            for name, key, data, expected in cases:
                output, wall, user = timed([Path(work) / name], data, args.timeout)
                native, clocks = verify(name, output, expected)
                print("native", name, key, sha256(data).hexdigest(), sha256(native).hexdigest(),
                      wall, user, clocks)
                done += 1
                samples = {tag: defaultdict(list) for tag in compilers}
                for i, order in enumerate(((old, new), (new, old), (old, new))):
                    for tag in order:
                        argv = command(compilers[tag], name, "run") + ["--engine", "interpreter"]
                        output, wall, user = timed(argv, data, args.timeout)
                        actual, clocks = verify(name, output, expected)
                        assert actual == native, (name, key, tag)
                        print("trial", name, key, tag, i, wall, user, json.dumps(clocks))
                        for metric, ns in dict(clocks, wall=wall, user=user).items():
                            samples[tag][metric].append(ns)
                        done += 1
                for metric in samples[old]:
                    a, b = (median(samples[tag][metric]) for tag in compilers)
                    print("median", name, key, metric, a, b, round(a / b, 4))
                    if metric == "wall":
                        total[0] += a
                        total[1] += b
            print("sum of wall medians (ns)", *total, "speedup", round(total[0] / total[1], 4))
            assert done == 105
    finally:
        print("expected=105", f"completed={done}", f"results={done}",
              "complete" if done == 105 else "failed, see exception")


if __name__ == "__main__":
    main()
