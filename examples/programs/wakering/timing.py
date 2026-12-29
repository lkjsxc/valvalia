"""Time process start plus execution. Compile outside the timed interval."""
import subprocess
from time import perf_counter


def sample(command, kind, width, turns):
    start = perf_counter()
    result = subprocess.run([*command, "load", kind, str(width), str(turns)],
                            check=True, stdout=subprocess.PIPE, timeout=900)
    elapsed = perf_counter() - start
    events = width * turns
    total = events * (width + turns) // 2
    expected = f"{kind} {events} {total}\n".encode()
    if result.stdout != expected:
        raise SystemExit(f"load mismatch {result.stdout!r}, expected {expected!r}")
    return elapsed


def measure(compiler, main, dest, rust, engine, full, run):
    grants = ["--grant", "args", "--grant", "out", "--grant", f"files={dest}"]
    if engine == "native":
        program = dest / "native"
        run(compiler, "build", main, "--no-store", *grants, "-o", program)
        command = [program]
    else:
        ir = dest / "fresh.vvair"
        run(compiler, "ir", main, "--no-store", "-o", ir)
        command = [compiler, "run", ir, "--engine", engine, "--no-store", *grants, "--"]
    cases = [(kind, 100, 10) for kind in ("heap", "periodic", "links", "ring")]
    if full:
        if engine == "native":
            cases += [("heap", 10000, 100), ("links", 10000, 20)]
        cases += [("periodic", 10000, 100), ("ring", 10000, 20)]
    for kind, width, turns in cases:
        reference = sample([rust], kind, width, turns)
        observed = sample(command, kind, width, turns)
        print(f"{kind} {width}x{turns} rust {reference:.6f} {engine} {observed:.6f} "
              f"ratio {observed/reference:.2f}", flush=True)
