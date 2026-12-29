"""Linux native sampling and a check of both scoped calls in fresh IR."""
from pathlib import Path
import subprocess
import time

from check import ROOT, WORK, V, FLAGS, compare, grants, run
from oracle import Trace


def pairs():
    ir = WORK / "tasks.vvair"
    run([V, "ir", ROOT / "main.vva", *FLAGS, "-o", ir])
    lines = ir.read_text().splitlines()
    found = set()
    for i, row in enumerate(lines):
        if row.startswith('fn "'):
            owner = row.split('"')[1].split('<')[0]
        elif row.endswith(" par"):
            assert all(" call " in line for line in lines[i + 1:i + 3])
            print("paired", owner, *lines[i:i + 3])
            found.add(owner)
    assert {"$std::task::spawn", "$std::slice::visit_chunks"} <= found


def sample(program, width, slots):
    events = ((0, "W", 0), (1, "R", 1), (2, "W", 2), (2, "W", 0),
              (0, "R", 2), (1, "W", 1)) * 4
    t = Trace(events, cores=3, names=("a", "b", "c"), offsets=(0, 1, 6),
              plan=(slots, 1, 1, 1, 0))
    count = 128
    data = WORK / "repeat.in"
    output = WORK / "repeat.out"
    data.write_text((t.source() + "\n") * count)
    expected = "".join(t.answer(i) for i in range(1, count + 1)).encode()
    peak = samples = 0
    with data.open("rb") as src, output.open("wb") as dst:
        with subprocess.Popen([program], stdin=src, stdout=dst) as proc:
            tasks = Path(f"/proc/{proc.pid}/task")
            deadline = time.monotonic() + 10
            try:
                while proc.poll() is None:
                    if time.monotonic() > deadline:
                        raise TimeoutError("native workload")
                    try:
                        peak = max(peak, len(list(tasks.iterdir())))
                        samples += 1
                    except FileNotFoundError:
                        break
                    time.sleep(0.0005)
                assert proc.wait(timeout=1) == 0
            finally:
                if proc.poll() is None:
                    proc.kill()
    compare(f"native grant={width} slots={slots}", output.read_bytes(), expected)
    assert samples > 0
    print(f"native grant={width} slots={slots} peak={peak} samples={samples} "
          f"matched {count} traces {len(expected)} bytes", flush=True)


if __name__ == "__main__":
    WORK.mkdir(parents=True, exist_ok=True)
    pairs()
    program = WORK / "repeat"
    for width in [1, 2, 4]:
        run([V, "build", ROOT / "main.vva", *FLAGS, *grants(width), "-o", program])
        for slots in [2, 4]:
            sample(program, width, slots)
