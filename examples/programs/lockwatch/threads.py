"""Match each scheduled run to a complete serial replay. Sample only native binaries."""
from pathlib import Path
import subprocess
import time

from oracle import expected


def matrix(fixture):
    cross = fixture("parallel").removeprefix("parallel 2 reverse ")
    serial = [
        cross,
        fixture("reader") + "\nresolve",
        fixture("history"),
        fixture("two"),
        fixture("choice"),
        fixture("spread"),
        fixture("locks") + "\nrequest +1 X R\nrequest 10 wrong1 W\nbegin 0\nunknown",
        fixture("fifo"),
        fixture("delta"),
        fixture("churn").replace("churn", "verify", 1),
    ]
    # A block without a prefix uses Table.apply, including for audit replay.
    for block in serial:
        yield block, block
    for slots in range(1, 5):
        for order in ("forward", "reverse"):
            prefix = f"parallel {slots} {order} "
            for block in serial:
                yield prefix + block, block
            if slots == 2:
                # Include a missing prior before the first capture, then a real
                # replay with opposite edge directions and identical IDs.
                for name in ("opposite", "old", "opposite"):
                    block = fixture(name)
                    yield prefix + block, block
                for name, header in [
                    ("multi", "capture 9"),
                    ("multi", "probe 9"),
                    ("spread", "probe 19"),
                    ("spread", "probe 1"),
                    ("spread", "probe 7"),
                ]:
                    block = header + "\n" + fixture(name).split("\n", 1)[1]
                    yield prefix + block, block

    for bad in ("0 forward replay", "5 reverse replay", "01 forward replay",
                "1 forward trace", "2 forward slots 2", "3 forward probe 1",
                "2 backward replay", "4 reverse audit 0 1", "2"):
        yield "parallel " + bad, "invalid"


def inputs(fixture):
    blocks, reference = zip(*matrix(fixture))
    history = set()
    want = "".join(expected(block, history) for block in reference).encode()
    data = ("\n--\n".join(blocks) + "\n").encode()
    assert len(data) <= 262144 and len(want) <= 8388608
    assert b"late 0 missed grant X 3R@6\nlate 0 missed grant X 2R@8\n" in want
    assert b"late 1 stale edge Y 1W@7 holder 2W@5\n" in want
    assert b"late 1 missed edge A 5R@15 holder 4W@14\n" in want
    return data, want, len(blocks)


def paired_calls(path):
    lines = path.read_text().splitlines()
    current = ""
    seen = set()
    for i, line in enumerate(lines):
        if line.startswith('fn "'):
            current = line.split('"')[1].split("<")[0]
        if line.startswith("@") and line.endswith(" par"):
            assert lines[i + 1].split()[1] == lines[i + 2].split()[1] == "call"
            seen.add(current)
            print(f"paired calls in {current} {line}")
    assert {"$std::task::spawn", "$std::slice::visit_chunks"} <= seen


def sample(binary, work, grant, slots, fixture, compare):
    # Use files for input and output so the target can finish without a reader.
    block = fixture("parallel").removeprefix("parallel 2 reverse ")
    count = 128
    heading = f"parallel {slots} reverse "
    data = ("\n--\n".join([heading + block] * count) + "\n").encode()
    want = expected(block).encode() * count
    assert len(data) <= 262144 and len(want) <= 8388608
    name = f"sample-{grant}-{slots}"
    src = work / (name + ".input")
    dest = work / (name + ".output")
    src.write_bytes(data)
    peak = samples = 0
    with src.open("rb") as source, dest.open("wb") as output:
        with subprocess.Popen([binary], stdin=source, stdout=output) as child:
            deadline = time.monotonic() + 60
            tasks = Path(f"/proc/{child.pid}/task")
            try:
                while child.poll() is None:
                    if time.monotonic() > deadline:
                        raise TimeoutError(name)
                    try:
                        peak = max(peak, len(list(tasks.iterdir())))
                        samples += 1
                    except FileNotFoundError:
                        break
                    time.sleep(0.0002)
            finally:
                if child.poll() is None:
                    child.kill()
                child.wait()
            assert child.returncode == 0 and peak > 0
    compare(name, dest.read_bytes(), want)
    print(f"native grant {grant}, slots {slots}, {count} runs, "
          f"{samples} samples, peak {peak} Linux tasks")


def verify(engine, rust, compiler, flags, grants, here, work, fixture, run, compare):
    data, want, count = inputs(fixture)
    (work / "threads.input").write_bytes(data)
    (work / "threads.expected").write_bytes(want)
    compare("scoped-rust", run([rust], data), want)
    ir = work / "main.vvair"
    run([compiler, "ir", here / "main.vva", *flags, "-o", ir])
    paired_calls(ir)
    for grant in (1, 2, 4):
        access = [*grants, "--grant", f"threads={grant}"]
        cmd = [compiler, "run", ir, *flags, "--engine", engine, *access]
        compare(f"{engine}-{grant}", run(cmd, data), want)
        print(f"{engine} grant {grant}, slots 1..4 both orders, "
              f"{count} runs and {len(want.splitlines())} lines matched Rust and Python")
        if engine == "native":
            binary = work / f"watch-{grant}"
            run([compiler, "build", ir, *flags, *access, "-o", binary])
            for slots in (2, 4):
                sample(binary, work, grant, slots, fixture, compare)
