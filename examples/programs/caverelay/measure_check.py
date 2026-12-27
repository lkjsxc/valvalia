"""Time fresh processes and collect peak RSS separately via GNU time."""
import os
from pathlib import Path
import signal
from statistics import median
import subprocess
from tempfile import TemporaryDirectory
import time

from work_check import SEED, attempts, prepare, sample


def timed(root, argv, data, timeout):
    (root / "stdin").write_bytes(data)

    def expired(*_):
        raise TimeoutError(argv)

    with (root / "stdin").open("rb") as inp, (root / "stdout").open("wb") as out:
        previous = signal.signal(signal.SIGALRM, expired)
        start = time.perf_counter_ns()
        try:
            with subprocess.Popen(argv, stdin=inp, stdout=out) as proc:
                try:
                    signal.setitimer(signal.ITIMER_REAL, timeout)
                    _, status, _ = os.wait4(proc.pid, 0)
                    proc.returncode = os.waitstatus_to_exitcode(status)
                    seconds = (time.perf_counter_ns() - start) / 1e9
                    assert proc.returncode == 0, (argv, proc.returncode)
                except TimeoutError:
                    proc.kill()
                    raise
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous)
    return (root / "stdout").read_bytes(), seconds


def resident(root, argv, data, expected, timeout):
    # wait4 on the direct child also counts this Python process's footprint
    # at fork. Start a small reaper first and check its child's answer too.
    peak = root / "peak"
    with subprocess.Popen(["/usr/bin/time", "-o", peak, "-f", "%M", *argv],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, start_new_session=True) as p:
        try:
            actual, _ = p.communicate(data, timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            raise
        assert p.returncode == 0 and actual == expected, (p.returncode, actual)
    return int(peak.read_text())


def command(root, compiler, ir, engine, timeout, grants):
    args = [arg for grant in grants for arg in ("--grant", grant)]
    if engine == "interpreter":
        return [compiler, "run", ir, "--engine", engine, *args]
    binary = root / "native"
    _, seconds = timed(root, [compiler, "build", ir, "-o", binary, *args], b"", timeout)
    print("native build", seconds)
    return [binary]


def scale(here, target, compiler, emit, engine, timeout, invoke):
    with TemporaryDirectory(dir=target) as tmp:
        root = Path(tmp)
        prepare(root, here)
        argv = command(root, compiler, emit(root), engine, timeout, ["input", "out", "threads=1"])
        for size in (1, 10):
            rows = attempts(size)
            data, expected = sample(rows, [len(rows)//2])
            samples = []
            for i in range(4):
                actual, seconds = timed(root, argv, data, timeout)
                assert actual == expected, (actual, expected)
                if i:
                    samples.append(seconds)
            print("scale", engine, SEED, len(rows), len(data), samples,
                  "median", median(samples), "peak KiB", resident(root, argv, data, expected, timeout))
            print("answer", size, actual.decode().replace("\n", "|"))


def phase_run(here, root, compiler, emit, engine, timeout, rows, fixed=False):
    path = prepare(root, here)
    if fixed:
        # The two samples have exactly four cells. Keep the general product intact.
        model = root / "model.vva"
        source = model.read_text()
        assert source.count("overlay: Vec<u8>") == 1
        model.write_text(source.replace("overlay: Vec<u8>", "overlay: [u8; 4]"))
        scenario = root / "scenario.vva"
        scenario.write_text(scenario.read_text().replace(
            "let mut overlay = Vec::new();", "assert_eq!(size, 4); let mut overlay = [0u8; 4];"
        ).replace("overlay.push(0u8)", "{}").replace("overlay.push(ORE)", "overlay[i] = ORE"))
    text = path.read_text()
    start = text.index("    let rows = decode")
    stop = text.index("        for i in 0..rows.len()", start)
    snippet = (here / "fixtures/phases.vva").read_text()
    text = text[:start] + snippet + text[stop:]
    path.write_text(text.replace("fn run(input:", "fn run(clock: &mut Clock, input:").replace(
        "pub fn main(mut input:", "pub fn main(mut clock: Clock, mut input:").replace(
        "run(&mut input,", "run(&mut clock, &mut input,"))
    argv = command(root, compiler, emit(root), engine, timeout,
                   ["clock", "input", "out", "threads=1"])
    data, expected = sample(rows, [len(rows)//2])
    actual, seconds = timed(root, argv, data, timeout)
    chunks = actual.split(expected)
    assert len(chunks) == 5 and chunks[-1] == b"", actual
    samples = []
    for i, line in enumerate(chunks[:-1]):
        label, number, *fields = line.split()
        assert label == b"ns" and int(number) == i and len(fields) == 4
        if i:
            samples.append([int(v) for v in fields])
    print("profile", engine, "array" if fixed else "vec", len(rows), len(data), seconds, "ns", samples,
          "median", [median(col) for col in zip(*samples)])


def phases(here, target, compiler, emit, engine, timeout, invoke):
    with TemporaryDirectory(dir=target) as tmp:
        phase_run(here, Path(tmp), compiler, emit, engine, timeout, attempts(10))


def reduction(here, target, compiler, emit, engine, timeout, invoke):
    source = (here / "fixtures/clone.vva").read_text()
    for kind, text in (("vec", source), ("array", source.replace("vec!", ""))):
        with TemporaryDirectory(dir=target) as tmp:
            root = Path(tmp)
            (root / "main.vva").write_text(text)
            argv = command(root, compiler, emit(root), engine, timeout, ["clock", "out"])
            output, _ = timed(root, argv, b"", timeout)
            lines = output.splitlines()
            assert len(lines) == 4
            samples = []
            for i, line in enumerate(lines):
                batch, ns, *answer = map(int, line.split())
                assert batch == i and answer == [600, 1, 0, 0, 0], line
                if i:
                    samples.append(ns)
            print("clone", engine, kind, "1200 ns", samples, "median", median(samples))


def overlay(here, target, compiler, emit, engine, timeout, invoke):
    original = attempts(10)
    longer = [(c, a, "0" + x, "0" + y) for c, a, x, y in original]
    for rows in (original, longer):
        for fixed in (False, True):
            with TemporaryDirectory(dir=target) as tmp:
                phase_run(here, Path(tmp), compiler, emit, engine, timeout, rows, fixed)
