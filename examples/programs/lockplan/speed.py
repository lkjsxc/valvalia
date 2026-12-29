"""Time equal, checked inputs outside source compilation. Run engines in sequence."""
import argparse
from pathlib import Path
import os
import statistics
import tempfile
import time

from check import HERE, FIX, ROOT, compare, execute
import oracle


def measure(work, repeats, samples, requests):
    v = Path(os.environ["VALVALIA_COMPILER"]).resolve()
    flags = ["--no-store", "--library-dir", v.parent / "library"]
    ir, elf, rust = work / "plan.vvair", work / "plan", work / "rust"
    execute([v, "ir", HERE / "main.vva", *flags, "-o", ir])
    grants = ["--grant", "input", "--grant", "out"]
    execute([v, "build", ir, *flags, *grants, "-o", elf])
    execute(["rustc", "--edition=2021", "-O", HERE / "witness.rs", "-o", rust])
    source = (FIX / "speed.in").read_text()
    engines = {"interpreter": [v, "run", ir, *flags, *grants, "--engine", "interpreter"],
               "native": [elf], "rust": [rust]}
    medians = {}
    total = 0
    for label, argv in engines.items():
        # Keep launches long enough to see more than process startup.
        n = repeats if label == "interpreter" else repeats * 200
        for mode, count in [("full", 0), ("demand", requests)]:
            data = source.replace("full", mode) * n
            expected = oracle.speed(count) * n
            times = []
            for _ in range(samples):
                start = time.perf_counter_ns()
                observed = execute(argv, data)
                times.append((time.perf_counter_ns() - start) / 1e6)
                compare(f"{label}-{mode}", observed, expected)
            ms = statistics.median(times)
            medians[label, mode] = ms / n
            total += n * samples
            print(label, mode, f"n={n} median_ms={ms:.3f} ms_per_batch={ms/n:.6f}", "raw_ms", *(round(t, 3) for t in times),
                  expected.splitlines()[0], flush=True)
    for mode in ("full", "demand"):
        ratio = medians["interpreter", mode] / medians["native", mode]
        print(mode, f"interpreter/native={ratio:.2f}")
    print(f"complete launches={samples * 6} batches={total}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--samples", type=int, default=3)
    parser.add_argument("--requests", type=int, default=48)
    args = parser.parse_args()
    assert args.samples > 0 and args.repeats > 0
    (ROOT / "target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "target") as directory:
        measure(Path(directory), args.repeats, args.samples, args.requests)
