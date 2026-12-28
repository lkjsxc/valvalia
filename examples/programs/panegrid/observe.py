"""Linux-only observation of the native program's thread count."""
import os
from pathlib import Path
import subprocess
import time

from check import HERE, WORK, run
from paired import workload


def observe():
    WORK.mkdir(parents=True, exist_ok=True)
    binary = WORK/"paired"
    run([os.environ["VALVALIA_COMPILER"], "build", HERE/"main.vva",
         "--entry", "threaded", "--grant", "input", "--grant", "out",
         "--grant", "threads=2", "-o", binary])
    run(["rustc", "--edition=2021", HERE/"reference.rs", "-o", WORK/"reference"])
    log = workload(HERE) * 32
    expected = run([WORK/"reference"], log)
    (WORK/"observed.log").write_bytes(log)
    peak = 0
    with (WORK/"observed.log").open("rb") as src, (WORK/"observed.out").open("wb") as dst:
        with subprocess.Popen([binary], stdin=src, stdout=dst) as process:
            tasks = Path(f"/proc/{process.pid}/task")
            deadline = time.monotonic() + 15
            while process.poll() is None:
                try:
                    peak = max(peak, len(os.listdir(tasks)))
                except FileNotFoundError:
                    break
                if time.monotonic() > deadline:
                    process.kill()
                    raise TimeoutError("native observation")
                time.sleep(0.0001)
            assert process.wait() == 0
    actual = (WORK/"observed.out").read_bytes()
    assert actual == expected and expected.count(b"F\n") == 32*24
    assert peak >= 2, f"sampled {peak} task(s), no sibling observed"
    print("native complete 768 frames, peak Linux tasks", peak)


if __name__ == "__main__":
    observe()
