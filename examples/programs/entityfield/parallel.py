"""Differential workloads for the two-way read-only grid scan."""
from pathlib import Path
import random
import subprocess
import time

from reference import simulate


def worlds():
    for seed in range(20):
        rng = random.Random(42000 + seed)
        size = 8 + seed % 7
        yield "reset\n"
        for i in range(size):
            # Place a common cluster across the cut and a second at the
            # opposite wall. Include exact ties and odd partition sizes.
            center = 98 if i % 4 == 3 else -2
            x = center + rng.randint(-2, 2)
            y = center + rng.randint(-2, 2)
            dx, dy = rng.randint(-2, 2), rng.randint(-2, 2)
            mass = rng.randint(1, 8)
            yield f"spawn {x} {y} {dx} {dy} {mass} 30 {3 + i % 4}\n"
        yield "tick\n"
        # Swap the largest ID into row zero, then put zero in the
        # second partition. Sorting both partitions alone cannot work.
        yield "unpos 0\np 0 -2 -2\nunvel 1\n"
        yield f"p {size - 1} -2 -2\np 2 -2 -2\n"
        yield "pairs\naudit\n"
        yield f"filter {1 + seed % 4} 2\n"
        for _ in range(5):
            target = rng.randrange(size)
            amount = rng.randint(1, 20)
            delay = rng.randint(0, 2)
            effect = rng.choice(("damage", "heal"))
            yield f"{effect} {target} {amount} {delay}\n"
        yield "damage 0 40 0\nremove 0\ntick\nsave\n"
        yield "spawn 0 0 -1 1 2 10 8\ntick\n"
        yield "has 0\nhas 256\npairs\ntick\nsave\n"


def verify_threads(command, rust, run, compare):
    text = "".join(worlds())
    expected = simulate(text)
    compare("serial seeded fields", expected, run([rust], text))
    for width in (1, 2):
        actual = run(command + ["--grant", f"threads={width}"], text)
        compare(f"threads={width}", expected, actual)
    print(f"20 seeds, widths 1 and 2, {len(expected.splitlines())} records each")


def observe_native(command, temp, run, compare):
    # Linux observation only. Look at this executable's own tasks, not
    # the compiler driver or other jobs. Width is an upper bound, so a
    # scheduler can complete the work before the observer gets a sample.
    executable = temp / "field"
    run([command[0], "build", command[2], "--grant", "input", "--grant", "out",
         "--grant", "threads=2", "-o", executable])
    script = "new\n" * 160 + "".join(f"p {i} 0 0\n" for i in range(160))
    script += "pairs\n" * 8
    source = temp / "input"
    trace = temp / "trace"
    source.write_text(script)
    peak = 0
    with source.open() as inp, trace.open("w") as out:
        with subprocess.Popen([executable], stdin=inp, stdout=out) as child:
            tasks = Path(f"/proc/{child.pid}/task")
            deadline = time.monotonic() + 30
            try:
                while child.poll() is None and peak < 2 and time.monotonic() < deadline:
                    try:
                        peak = max(peak, len(list(tasks.iterdir())))
                    except FileNotFoundError:
                        break
                    time.sleep(0.0002)
                if child.wait(timeout=30):
                    raise SystemExit("native thread observation failed")
            finally:
                if child.poll() is None:
                    child.kill()
    compare("native thread observation", simulate(script), trace.read_text())
    print(f"native threads observed concurrently on Linux: {peak}")
