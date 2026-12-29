"""Compare both submission orders and observe the native process width."""
import os
from pathlib import Path
import subprocess
import time


def observe(cmd, dest):
    # Use a regular file so a full stdout pipe cannot stall a worker.
    # Observe only the just-created child. A too-short sampling window
    # is inconclusive, so allow several attempts to see both threads.
    peak = 0
    for _ in range(5):
        with (dest / "parallel.out").open("wb") as log:
            with subprocess.Popen(cmd, stdout=log) as proc:
                deadline = time.monotonic() + 20
                tasks = Path(f"/proc/{proc.pid}/task")
                try:
                    while proc.poll() is None:
                        if time.monotonic() >= deadline:
                            raise TimeoutError(cmd)
                        try:
                            peak = max(peak, len(os.listdir(tasks)))
                        except FileNotFoundError:
                            break
                        if peak >= 2:
                            break
                        time.sleep(0.0001)
                    if proc.wait(timeout=20):
                        raise SystemExit("parallel execution failed")
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait()
        if peak >= 2:
            print(f"observed {peak} native threads", flush=True)
            return (dest / "parallel.out").read_bytes()
    raise SystemExit("could not observe the second native thread")


def verify_pair(compiler, engine, root, dest, sequential, run, compare):
    args = ["--grant", "args", "--grant", "out", "--grant", f"files={root}",
            "--grant", "threads=2", "--no-store"]
    main = root / "main.vva"
    if engine == "native":
        binary = dest / "parallel"
        run(compiler, "build", main, *args, "-o", binary)
    for order in ["forward", "reverse"]:
        cases = ["pair", order, "tiny.txt", "busy.txt"]
        if engine == "native":
            actual = run(binary, *cases)
        else:
            actual = run(compiler, "run", main, "--engine", engine, *args, "--", *cases)
        compare(engine + " " + order, actual, sequential["tiny.txt"] + sequential["busy.txt"])
    if engine == "native":
        # Keep both arms busy long enough to observe them in /proc.
        actual = observe([binary, "pair", "forward", "busy.txt", "busy.txt"], dest)
        compare("native simultaneous", actual, sequential["busy.txt"] * 2)


def verify_inputs(base, dest, run, compare):
    cases = [
        (b"clients 0\n", b"invalid line 1\n"),
        (b"clients 1\nqueue 2\n", b"invalid line 3\n"),
        (b"\xff", b"input 1 invalid UTF-8\n"),
        (b"a" * 4097, b"input 1 too large\n"),
    ]
    for data, expected in cases:
        (dest / "bad.txt").write_bytes(data)
        compare("invalid scenario", run(*base, f"files={dest}", "--", "service", "bad.txt"),
                expected)
    compare("missing argument", run(*base, f"files={dest}", "--", "pair"),
            b"invalid arguments\n")
