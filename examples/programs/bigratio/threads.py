"""Observe native parallelism externally, without adding program authority."""
import math
import os
from pathlib import Path
import subprocess
import sys
import time

from speed import HERE, ROOT, WORK


def observe(width):
    exe = WORK / f"tree-{width}"
    subprocess.run([os.environ["VALVALIA_COMPILER"], "build", str(HERE / "main.vva"),
                    "--grant", "input", "--grant", "out", "--grant", f"threads={width}",
                    "-o", str(exe)], cwd=ROOT, timeout=45, check=True)
    source = WORK / "tree-input.txt"
    dest = WORK / f"tree-{width}.txt"
    peak = 0
    with source.open("rb") as inp, dest.open("wb") as out:
        with subprocess.Popen([str(exe)], stdin=inp, stdout=out) as process:
            try:
                deadline = time.monotonic() + 20
                tasks = Path(f"/proc/{process.pid}/task")
                while process.poll() is None:
                    if time.monotonic() > deadline:
                        raise TimeoutError("native tree")
                    try:
                        peak = max(peak, len(os.listdir(tasks)))
                    except FileNotFoundError:
                        break
                    time.sleep(0.0002)
                if process.wait(timeout=1) != 0:
                    raise ValueError("native tree failed")
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
    if dest.read_bytes() != (WORK / "tree-expected.txt").read_bytes():
        raise ValueError(f"width {width} produced the wrong product")
    if peak != width:
        raise ValueError(f"requested {width} threads, observed peak {peak}")
    return peak


def probe():
    if not sys.platform.startswith("linux"):
        raise RuntimeError("thread observation needs Linux /proc")
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(50000)
    WORK.mkdir(exist_ok=True, parents=True)
    # Repeat to leave a sampling window even on a fast host. One range
    # crosses the root split, so both arms consult the same span.
    request = b":tree 1..=3000\n"
    expected = (str(math.factorial(3000))+"\n").encode()
    (WORK / "tree-input.txt").write_bytes(request*12)
    (WORK / "tree-expected.txt").write_bytes(expected*12)
    peaks = [observe(w) for w in (1, 2)]
    print("native tree complete 24/24 observed peak threads", *peaks, flush=True)


if __name__ == "__main__":
    probe()
