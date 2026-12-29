"""Observe the thread count of just the native Hop Encode process on Linux."""
from pathlib import Path
import subprocess
import time


def observe(compiler, source, tmp):
    exe = tmp / "parallel"
    subprocess.run([compiler, "build", source, "--no-store", "--grant", "input",
                    "--grant", "out", "--grant", "threads=2", "-o", exe],
                   timeout=60, check=True)
    n = 4096
    request = tmp / "request"
    answer = tmp / "answer"
    # Two nontrivial sections, with a forward branch spanning the join.
    request.write_text("parallel jmp exit|" + "ret|" * (n-1) + "ret;" +
                       "ret|" * n + "exit:|ret\n")
    peak = 0
    with request.open() as src, answer.open("w") as dest:
        with subprocess.Popen([exe], stdin=src, stdout=dest) as proc:
            deadline = time.monotonic() + 30
            directory = Path(f"/proc/{proc.pid}/task")
            while proc.poll() is None:
                if time.monotonic() > deadline:
                    proc.kill()
                    raise TimeoutError("native parallel check")
                try:
                    peak = max(peak, len(list(directory.iterdir())))
                except FileNotFoundError:
                    break
                time.sleep(0.0002)
            assert proc.wait(timeout=1) == 0
    assert answer.read_text() == "2 e900200000" + "c3" * (2*n + 1) + "\n"
    assert peak == 2, f"observed {peak} tasks"
    print(f"native parallel execution observed {peak} tasks, bytes matched", flush=True)
