"""Process wall times for one fixed, independently checked noise mix."""
from pathlib import Path
import os
import random
import statistics
import subprocess
import sys
import time

from oracle import Track, frames, sheet, stereo


def workload():
    rng = random.Random(241)
    banks = {k: [rng.randint(-256, 256) for _ in range(32)] for k in "abcd"}
    tracks = []
    for k in range(4):
        changes = []
        for step in range(1, 8):
            for c in range(2):
                changes.append((step * 64, c, "abcd"[(step + k + c) % 4]))
        noise = [rng.randint(-32768, 32767) for _ in range(512)]
        tracks.append(Track(f"n{k}", 0, "abcd"[k], "abcd"[(k+1) % 4], noise, changes))
    return banks, tracks


def invoke(command, data, want):
    start = time.perf_counter_ns()
    result = subprocess.run(command, input=data, stdout=subprocess.PIPE,
                            timeout=450, check=True).stdout
    elapsed = (time.perf_counter_ns() - start) / 1e9
    if result != want:
        raise AssertionError(f"speed mismatch {result[:100]!r} vs {want[:100]!r}")
    return elapsed


def measure(command, label, repeats, rust=False):
    bank, tracks = workload()
    expected = stereo(frames(bank, tracks)).encode()
    body = sheet(bank, tracks)
    for mode, peak in [("mix", 1086), ("ring 1", 512), ("ring 32", 512)]:
        name = "bench-" + mode if rust and mode.startswith("ring") else mode
        data = (name + "\n" + body).encode()
        times = [invoke(command, data, expected) for _ in range(repeats)]
        print(f"{label} {mode.replace(' ', '-')} seconds {statistics.median(times):.6f} "
              f"sums {peak} products {4*512*32*2} frames 543 repeats {repeats}", flush=True)


def executable(engine, ir, temp, grants):
    v = Path(os.environ["VALVALIA_COMPILER"])
    flags = ["--no-store", "--library-dir", v.parent / "library"]
    if engine == "native":
        binary = temp / "speed"
        subprocess.run([v, "build", ir, *flags, *grants, "-o", binary], check=True, timeout=60)
        return [binary]
    return [v, "run", ir, *flags, "--engine", engine, *grants]


if __name__ == "__main__":
    engine, source, output = sys.argv[1:]
    command = executable(engine, Path(source), Path(output), ["--grant", "input", "--grant", "out"])
    measure(command, engine, 1 if engine == "interpreter" else 5)
    print(engine, "speed complete 3/3")
