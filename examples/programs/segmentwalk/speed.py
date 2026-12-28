"""Time the Rust model or a fresh checked IR invocation, excluding compilation."""
from pathlib import Path
import subprocess
import time


def measure(label, command, fixture):
    start = time.perf_counter()
    result = subprocess.run(command, input=fixture.read_bytes(), stdout=subprocess.PIPE,
                            check=True, timeout=600)
    elapsed = time.perf_counter() - start
    expected = fixture.with_suffix(".txt").read_bytes()
    if result.stdout != expected:
        raise SystemExit(f"{label} expected {expected!r} got {result.stdout!r}")
    print(f"{label} {elapsed:.3f}s {expected.decode().strip()}", flush=True)
    return elapsed


def transfer(folder, work, model, compiler, engine):
    ir = Path(work) / "stream.vvair"
    subprocess.run([compiler, "ir", folder / "main.vva", "-o", ir], timeout=50, check=True)
    fixture = folder / "fixtures" / "11.sw"
    reference = measure("Rust -O", [model], fixture)
    elapsed = measure(engine, [compiler, "run", ir, "--engine", engine,
                               "--grant", "input", "--grant", "out"], fixture)
    print(f"{engine}/Rust wall time {elapsed / reference:.2f}x")
