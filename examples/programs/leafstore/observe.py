"""Optional Linux observation of native execution, separate from correctness."""
import os
from pathlib import Path
import subprocess
import tempfile
import time

from check import COMPILER, MAIN, ROOT, Model


def fixture(work):
    commands = []
    expected = []
    rows = {}

    def scan(serial):
        model = Model()
        model.rows = rows
        model.scan()
        for reader in range(4):
            expected.append(f"reader {reader} {serial}")
            expected.extend(model.expected)

    for i in range(24):
        scan(i)
        batch = Model()
        batch.rows = rows
        for j in range(500 if i == 0 else 8):
            batch.put(j.to_bytes(2, "big"), bytes([i]) * 24)
        (work / str(i)).write_text("\n".join(batch.commands) + "\n")
        commands.append(f"batch {i}")
    scan(24)
    return "\n".join(commands) + "\n", ("\n".join(expected) + "\n").encode()


def observe(root):
    work = root / "db"
    work.mkdir()
    program = root / "snapshots"
    command = [COMPILER, "build", MAIN, "--entry", "snapshots", "--grant", f"work={work}",
               "--grant", "threads=8", "--grant", "input", "--grant", "out", "-o", program]
    subprocess.run(command, cwd=ROOT, check=True, timeout=120)
    script, expected = fixture(work)
    (root / "input").write_text(script)
    peak = 0
    with (root / "input").open("rb") as data, (root / "output").open("wb") as out:
        child = subprocess.Popen([program], cwd=ROOT, stdin=data, stdout=out)
        deadline = time.monotonic() + 120
        try:
            while child.poll() is None and time.monotonic() < deadline:
                try:
                    peak = max(peak, len(os.listdir(f"/proc/{child.pid}/task")))
                except FileNotFoundError:
                    break
                if peak >= 5:
                    break
                time.sleep(0.00005)
            if child.wait(timeout=max(1, deadline - time.monotonic())):
                raise AssertionError(("native exit", child.returncode))
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
    if (root / "output").read_bytes() != expected:
        raise AssertionError("snapshot rows differ")
    if peak < 5:
        raise AssertionError(f"100 scans matched, only {peak} simultaneous tasks observed")
    print(f"100/100 scans complete, {len(expected.splitlines())} lines matched, "
          f"{peak} simultaneous tasks observed")


if __name__ == "__main__":
    target = ROOT / "target"
    target.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target, prefix="readers-") as directory:
        observe(Path(directory))
