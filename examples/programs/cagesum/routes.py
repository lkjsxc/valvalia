"""Run the same bounded streams through prebuilt programs in empty directories."""
from hashlib import sha256
import os
from pathlib import Path
import platform
from statistics import median
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter


def require(ok, message):
    if not ok:
        raise AssertionError(message)


def compare(name, expected, actual):
    if actual == expected:
        return
    for i, (x, y) in enumerate(zip(expected.split(b"\n"), actual.split(b"\n")), 1):
        if x != y:
            raise AssertionError(f"{name} record {i} expected {x[:320]!r}, got {y[:320]!r}")
    raise AssertionError(f"{name} length expected {len(expected)}, got {len(actual)}")


def run(command, data=b"", timeout=300):
    with TemporaryDirectory() as directory:
        begin = perf_counter()
        p = subprocess.run(command, input=data, capture_output=True, timeout=timeout, cwd=directory)
        elapsed = perf_counter() - begin
        require((p.returncode, p.stderr) == (0, b""), (command, p.returncode, p.stderr[:4096]))
        require(not os.listdir(directory), (command, "unexpected file effect"))
    return p.stdout, elapsed


def routes(directory, announce=True):
    build = Path(directory).resolve()
    compiler = Path(os.environ["VALVALIA_COMPILER"]).resolve()
    if announce:
        print("host", platform.node(), "compiler", sha256(compiler.read_bytes()).hexdigest())
    return {
        "rust": [build / "reference"],
        "native": [build / "native"],
        "interpreter": [compiler, "run", build / "solver.vvair", "--engine", "interpreter",
                        "--grant", "input", "--grant", "out", "--no-store",
                        "--library-dir", compiler.parent / "library"],
    }


def batches(commands, data, rows=32, timeout=300):
    # Split only at LF. Preserve empty records, embedded CR and the final LF policy.
    lines = data.split(b"\n")
    parts = [line + b"\n" for line in lines[:-1]]
    if lines[-1]:
        parts.append(lines[-1])
    require(parts and b"".join(parts) == data, "empty or altered input")
    results = {}
    print("input", len(parts), "sha256", sha256(data).hexdigest(), flush=True)
    for name, cmd in commands.items():
        out, seconds = [], 0
        for i in range(0, len(parts), rows):
            chunk = parts[i:i+rows]
            response, elapsed = run(cmd, b"".join(chunk), timeout)
            require(response.endswith(b"\n") and response.count(b"\n") == len(chunk),
                    (name, i, "record framing"))
            out.append(response)
            seconds += elapsed
            if rows == 1 and len(parts) >= 10 and (i + 1) % 5 == 0:
                print("progress", name, i + 1, "of", len(parts), "records", round(seconds, 3),
                      "seconds", flush=True)
        results[name] = b"".join(out)
        print(name, len(parts), "seconds", round(seconds, 6), "output sha256",
              sha256(results[name]).hexdigest(), flush=True)
    return results


def measure(commands, data, expected, repeats=3):
    print("matched sample", sha256(data).hexdigest(), "warmup 1 repeats", repeats)
    times = {name: [] for name in commands}
    order = list(commands)
    for k in range(repeats + 1):
        for name in order if k % 2 == 0 else reversed(order):
            output, elapsed = run(commands[name], data)
            compare("repeat " + name, expected[name], output)
            if k:
                times[name].append(elapsed)
    for name, samples in times.items():
        print(name, "median seconds", median(samples), "samples", samples)


def changed_answer(original, mutant):
    try:
        compare("mutation", original, mutant)
    except AssertionError as e:
        print("caught", str(e)[:200])
    else:
        raise AssertionError("missed changed result")
