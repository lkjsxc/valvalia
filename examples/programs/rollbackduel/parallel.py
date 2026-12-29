"""Check joined execution, announcement order and observed native tasks."""
from pathlib import Path
import re
import subprocess
from time import monotonic, sleep


def executing(script, execution):
    lines = []
    for line in script.splitlines():
        fields = line.split()
        if fields[0] in ("history", "saved"):
            width = fields[1] if len(fields) > 1 else "256"
            line = f"{fields[0]} {width} {execution}"
        lines.append(line + "\n")
    return "".join(lines)


def observe(executable, script, expected, work, compare):
    # Use ordinary files so the child never needs the polling thread to
    # drain a pipe. Sampling may miss short-lived workers.
    data = work / "repeat.txt"
    data.write_text(script)
    stdout = work / "repeat.out"
    stderr = work / "repeat.err"
    counts = []
    with data.open("rb") as src, stdout.open("wb") as out, stderr.open("wb") as err:
        with subprocess.Popen([executable], stdin=src, stdout=out, stderr=err) as p:
            tasks = Path(f"/proc/{p.pid}/task")
            deadline = monotonic()+30
            try:
                while p.poll() is None:
                    if monotonic() > deadline:
                        raise TimeoutError(executable)
                    try:
                        counts.append(len(list(tasks.iterdir())))
                    except FileNotFoundError:
                        break
                    sleep(0.0002)
            finally:
                if p.poll() is None:
                    p.kill()
                p.wait()
    if p.returncode or stderr.stat().st_size:
        raise SystemExit(f"sample failed {p.returncode}: {stderr.read_text()[:500]}")
    compare("repeated native execution", stdout.read_text(), expected)
    if not counts:
        raise SystemExit("no Linux task samples")
    return len(counts), max(counts)


def check(run, compare, compiler, flags, engine, source, work, fixture, delayed):
    ir = work / "joined.vvair"
    run([compiler, "ir", source, *flags, "-o", ir])
    pairs = re.findall(r"^@\S+ par\n@\S+ call \d+ (\d+) .*\n@\S+ call \d+ \1 ",
                       ir.read_text(), re.MULTILINE)
    assert pairs, "no checked parallel call pair"
    print(f"{len(pairs)} paired call site(s) in freshly emitted IR", flush=True)
    grants = ["--grant", "input", "--grant", "out"]
    base = [compiler, "run", ir, *flags, "--engine", engine, *grants]
    text = "".join(fixture(name) for name in (
        "history", "corrections", "official", "window", "prediction",
        "reissue", "wrap", "batch", "split", "shutdown", "threads"))
    serial = executing(text, "serial")
    expected = "".join(delayed(serial, 0))
    compare("serial", run(base, serial), expected)
    for width in (1, 2, 4):
        grant = ["--grant", f"threads={width}"]
        for order in ("parallel", "reversed"):
            script = executing(text, order)
            compare(f"{width} {order}", run(base + grant, script), expected)
        print(f"{engine} threads={width} both slot orders matched {len(expected.splitlines())} lines",
              flush=True)
        if engine == "native":
            exe = work / f"sample-{width}"
            run([compiler, "build", ir, *flags, *grants, *grant, "-o", exe])
            repeated = fixture("threads") * 128
            wanted = "".join(delayed(repeated, 0))
            samples, peak = observe(exe, repeated, wanted, work, compare)
            print(f"grant {width} repeated 128 matches, {samples} samples, peak {peak} Linux tasks",
                  flush=True)
    print(f"{engine} complete 6/6 parallel schedules and serial control")
