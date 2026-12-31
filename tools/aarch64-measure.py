"""Measure Linux process launch and integer-loop throughput on the same CPU."""
import json
import os
from pathlib import Path
import platform
import shutil
from statistics import median
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
HELLO = b"Hello from valvalia.\n\0\xffA\n"
COUNTS = (1024, 2 ** 22)
ARCHES = ("x86_64", "aarch64")


def reference(count):
    state = 0x9e3779b97f4a7c15
    mask = 2 ** 64 - 1
    for _ in range(count):
        state ^= (state << 13) & mask
        state ^= state >> 7
        state ^= (state << 17) & mask
    return f"{state}\n".encode()


def timed(command, expected):
    start = time.perf_counter_ns()
    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    elapsed = time.perf_counter_ns() - start
    if result.stdout != expected or result.stderr:
        raise ValueError((command, result.stdout, result.stderr, expected))
    return elapsed


def samples(work, compiler, emulator, source, cases, repeats):
    results = {arch: [] for arch in ARCHES}
    commands = {}
    for arch in ARCHES:
        binary = work / arch
        subprocess.run([compiler, "build", source, "--target", f"{arch}-linux", "--no-store",
                        "-o", binary], check=True)
        commands[arch] = [emulator, binary] if arch == "aarch64" else [binary]
    # Two warmups. Alternate both route and input order. Measure fresh processes.
    for trial in range(repeats + 2):
        for arch in ARCHES[::1 if trial % 2 else -1]:
            durations = [0] * len(cases)
            for i in range(len(cases))[::1 if (trial // 2) % 2 else -1]:
                args, expected = cases[i]
                durations[i] = timed([*commands[arch], *args], expected)
            if trial >= 2:
                results[arch].append(durations)
    return results


def main():
    compiler = Path(sys.argv[1]).resolve()
    emulator = os.environ.get("VALVALIA_QEMU_AARCH64") or shutil.which("qemu-aarch64") or "qemu-aarch64-static"
    os.chdir(ROOT)
    loop = "tests/fixtures/aarch64/throughput.vva"
    cases = [([str(n)], reference(n)) for n in COUNTS]
    timed([compiler, "run", loop, "--engine", "interpreter", "--no-store", "--", *cases[0][0]], cases[0][1])
    with tempfile.TemporaryDirectory(dir=ROOT / "target") as directory:
        work = Path(directory)
        startup = samples(work, compiler, emulator, "examples/hello.vva", [([], HELLO)], 32)
        loops = samples(work, compiler, emulator, loop, cases, 12)
    latency = {arch: median(x[0] for x in times) for arch, times in startup.items()}
    slopes = {arch: median(large - small for small, large in times) for arch, times in loops.items()}
    if min(slopes.values()) <= 0:
        raise ValueError("loop deltas too small for this host")
    rate = {arch: 1e9 * (COUNTS[1] - COUNTS[0]) / elapsed for arch, elapsed in slopes.items()}
    print(json.dumps({
        "platform": platform.platform(), "cpus": sorted(os.sched_getaffinity(0)),
        "emulator": subprocess.check_output([emulator, "--version"], text=True).splitlines()[0],
        "hello_launch_to_exit_ns": startup, "loop_counts": COUNTS, "loop_launch_to_exit_ns": loops,
        "median_hello_ns": latency, "iterations_per_second": rate,
        "qemu_relative_to_x86_64": {"latency": latency["aarch64"] / latency["x86_64"],
                                  "throughput": rate["aarch64"] / rate["x86_64"]},
    }))


if __name__ == "__main__":
    main()
