"""Measure one local execution route. Check every timed output."""
import argparse
import os
from pathlib import Path
import statistics
import subprocess
from tempfile import TemporaryDirectory
import time

import oracle

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def workload(layout, shape):
    lines = ["video 16 12 30 8", "stream", "layout " + layout, "stats"]
    at = [8]*4 if shape == "overlap" else [8, 24, 40, 56]
    for position in range(1, 65):
        lines.append(bytes((37*position + 17*i) % 256 for i in range(192)).hex())
        for name, trigger in enumerate(at, 1):
            if position == trigger:
                lines.append(f"save {name} 8 4")
        if position == 60:
            lines.extend(["step 14"] * 8)
    lines.append("end")
    return ("\n".join(lines)+"\n").encode()


def run(args, data=b""):
    return subprocess.run(args, input=data, capture_output=True, check=True, timeout=120).stdout


def command(engine, work, source=HERE / 'main.vva'):
    if engine == "rust":
        exe = work / "rust"
        run(["rustc", "-O", "--edition=2021", HERE / "witness.rs", "-o", exe])
        return [exe]
    v = Path(os.environ["VALVALIA_COMPILER"]).resolve()
    options = ["--no-store", "--library-dir", v.parent / "library"]
    grants = ["--grant", "input", "--grant", "out"]
    if source == HERE / "main.vva":
        grants.extend(["--grant", "threads=1"])
    ir = work / "clip.vvair"
    run([v, "ir", source, *options, "-o", ir])
    if engine == "interpreter":
        return [v, "run", ir, *options, "--engine", engine, *grants]
    exe = work / "clip"
    run([v, "build", ir, *options, *grants, "-o", exe])
    return [exe]


def reduced(engine, work, repeats):
    cmd = command(engine, work, HERE / "fixtures/hex-loop.vva")
    for variant in (0, 1):
        data = bytes([variant]) + bytes(range(192))
        expected = b"%d\n" % (96 * (384 + ord("3")))
        times = []
        for _ in range(repeats):
            start = time.perf_counter_ns()
            assert run(cmd, data) == expected
            times.append((time.perf_counter_ns() - start) / 1e6)
        print(engine, "reserved" if variant else "chars", statistics.median(times), "ms", times)
    print(f"PASS {engine} {2*repeats}/{2*repeats} hex conversions complete")


def measure(engine, work, repeats):
    cmd = command(engine, work)
    count = 0
    for shape in ("overlap", "disjoint"):
        for layout in ("shared", "copy"):
            data = workload(layout, shape)
            expected = oracle.simulate(data)
            times = []
            for _ in range(repeats):
                start = time.perf_counter_ns()
                output = run(cmd, data)
                times.append((time.perf_counter_ns()-start) / 1e6)
                assert output == expected, (output[-120:], expected[-120:])
            metrics = " / ".join(output.decode().splitlines()[-3:])
            print(engine, shape, layout, f"{statistics.median(times):.3f} ms",
                  metrics, "samples", *(round(t, 3) for t in times), flush=True)
            count += len(times)
    print(f"PASS {engine} {count}/{4*repeats} measured exports complete")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=("native", "interpreter", "rust"))
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--hex", action="store_true")
    args = parser.parse_args()
    if args.hex and args.engine == "rust":
        parser.error("--hex measures the two valvalia loops")
    assert args.repeats > 0
    (ROOT / "target").mkdir(exist_ok=True)
    with TemporaryDirectory(dir=ROOT/"target") as directory:
        (reduced if args.hex else measure)(args.engine, Path(directory), args.repeats)
