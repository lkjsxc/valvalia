"""In-program timings. Include grammar setup, parsing and rendering."""
from statistics import median
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
CASES = {
    "depth": "X" + "(" * 80 + "1" + ")" * 80,
    "table": "K{" + ",".join(f'key{i}: "abc"' for i in range(100)) + "}",
    "prefix": "RA=" + "|".join("B" + c for c in "bcdefghijklmnopq") +
              ";B=" + "a" * 512 + ":" + "a" * 512 + "!",
}


def run(compiler, engine, oracle):
    batch = []
    labels = []
    for name, request in CASES.items():
        for mode in ["plain", "memo"]:
            batch.append(request if mode == "plain" else request[0].lower() + request[1:])
            labels.append(name + "-" + mode)
    expected = subprocess.check_output([oracle, *batch], text=True, timeout=10).splitlines()
    repeats = 1
    results = subprocess.check_output(
        [compiler, "run", HERE / "bench.vva", "--engine", engine, "--grant", "args",
         "--grant", "out", "--grant", "clock", "--", *(batch * repeats)],
        timeout=45, text=True).splitlines()
    samples = {label: [] for label in labels}
    for label, line, want in zip(labels * repeats, results, expected * repeats, strict=True):
        ns, got = line.split(" ", 1)
        if got != want:
            raise SystemExit(f"{label}: expected {want!r}, got {got!r}")
        samples[label].append(int(ns))
    for label, values in samples.items():
        print(f"{engine} {label} median_ns {median(values)} samples {values}", flush=True)
