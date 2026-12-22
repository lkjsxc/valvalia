"""Matched comparison of the original and chunked workloads on one host."""

import os
from pathlib import Path
import runpy
from statistics import median
import subprocess
import sys
import tempfile
from time import perf_counter_ns


def previous(revision, filename):
    return subprocess.check_output(["git", "show", f"{revision}:{filename}"])


def build(compiler, work, task, variant):
    source = work / f"{task}-{variant}"
    source.mkdir()
    if task == "matmul":
        kernel = Path("examples/llama/math.vva")
        data = kernel.read_bytes() if variant == "chunks" else previous("07de34aa", kernel)
        (source / "math.vva").write_bytes(data)
        # The input repeats every 17 rows. Products and sums are exact in f32.
        dots = [sum(((i + 3*j) % 17 - 8) * (j % 5 - 2) for j in range(288))
                for i in range(17)]
        program = Path("bench/chunk-matmul.vva").read_text()
        expected = ", ".join(f"{value}.0f32" for value in dots)
        if f"let expected = [{expected}]" not in program:
            raise ValueError("matrix oracle mismatch")
        (source / "main.vva").write_text(program)
        grants = ["--grant", "clock", "--grant", "out"]
    else:
        if variant == "chunks":
            (source / "log.vva").write_bytes(Path("tests/par/log.vva").read_bytes())
            data = Path("tests/par/log_chunks.vva").read_bytes()
        else:
            data = previous("1031f917", "tests/par/log.vva")
        (source / "main.vva").write_bytes(data)
        grants = ["--grant", "input", "--grant", "out"]
    ir = source / "program.vvair"
    subprocess.run([compiler, "ir", source / "main.vva", "--library-dir", "library",
                    "--no-store", "-o", ir], check=True)
    projection = ir.read_text()
    paired = any(line.endswith(" par") for line in projection.splitlines())
    visitor = 'fn "$std::slice::visit_chunks<' in projection and '"split_at_mut"' in projection
    if visitor != (variant == "chunks") or paired != (variant == "chunks" or task == "log"):
        raise ValueError(f"unexpected scheduling in {source}")
    for width in (1, 2, 8):
        image = source / str(width)
        subprocess.run([compiler, "build", ir, "--runtime-source", "library/runtime.vva",
                        "--inline-limit", "64", "--no-store", *grants,
                        "--grant", f"threads={width}", "-o", image], check=True)
        yield image


def measure(compiler, work):
    data = work / "sample"
    expected = runpy.run_path("bench/paired-log.py")["workload"](data)
    print("Logical CPUs", sorted(os.sched_getaffinity(0)), flush=True)
    for task in ("matmul", "log"):
        images = [image for version in ("original", "chunks")
                  for image in build(compiler, work, task, version)]
        times = {image: [] for image in images}
        for trial in range(7):
            shift = trial % len(images)
            order = images[shift:] + images[:shift]
            if trial % 2:
                order.reverse()
            for image in order:
                with data.open("rb") as stream:
                    start = perf_counter_ns()
                    run = subprocess.run([image], stdin=stream, capture_output=True,
                                         timeout=60, check=True)
                    ms = (perf_counter_ns() - start) / 1e6
                if run.stderr or (task == "log" and run.stdout != expected):
                    raise ValueError(f"incorrect result from {image}: {run.stderr!r}")
                if task == "matmul":
                    ms = int(run.stdout) / 8e6
                if trial:
                    times[image].append(ms)
        for image, samples in times.items():
            print(image.relative_to(work), "ms", *(f"{t:.3f}" for t in samples),
                  "median", f"{median(samples):.3f}", flush=True)
    print("expected=84 completed=84 complete")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python3 bench/chunks.py COMPILER")
    binary = Path(sys.argv[1]).resolve()
    os.chdir(Path(__file__).resolve().parents[1])
    Path("target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir="target", prefix="chunks.") as directory:
        measure(binary, Path(directory))
