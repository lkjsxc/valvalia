"""Linux wait4 measurements of the specific child, with native build separate."""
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
                    _, status, usage = os.wait4(proc.pid, 0)
                    proc.returncode = os.waitstatus_to_exitcode(status)
                    seconds = (time.perf_counter_ns() - start) / 1e9
                    assert proc.returncode == 0, (argv, proc.returncode)
                except TimeoutError:
                    proc.kill()
                    raise
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous)
    return (root / "stdout").read_bytes(), seconds, usage.ru_maxrss


def command(root, compiler, ir, engine, timeout, grants):
    args = [arg for grant in grants for arg in ("--grant", grant)]
    if engine == "interpreter":
        return [compiler, "run", ir, "--engine", engine, *args]
    binary = root / "native"
    _, seconds, kib = timed(root, [compiler, "build", ir, "-o", binary, *args], b"", timeout)
    print("native build", seconds, kib)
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
                actual, seconds, kib = timed(root, argv, data, timeout)
                assert actual == expected, (actual, expected)
                if i:
                    samples.append((seconds, kib))
            print("scale", engine, SEED, len(rows), len(data), samples,
                  "median", median(t for t, _ in samples), "peak KiB", max(k for _, k in samples))
            print("answer", size, actual.decode().replace("\n", "|"))


def phase_run(here, root, compiler, emit, engine, timeout, rows):
    path = prepare(root, here)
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
    actual, seconds, kib = timed(root, argv, data, timeout)
    chunks = actual.split(expected)
    assert len(chunks) == 5 and chunks[-1] == b"", actual
    samples = []
    for i, line in enumerate(chunks[:-1]):
        label, number, *fields = line.split()
        assert label == b"ns" and int(number) == i and len(fields) == 4
        if i:
            samples.append([int(v) for v in fields])
    print("profile", engine, len(rows), len(data), seconds, kib, "ns", samples,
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
            output, _, _ = timed(root, argv, b"", timeout)
            lines = output.splitlines()
            assert len(lines) == 4
            samples = []
            for i, line in enumerate(lines):
                batch, ns, *answer = map(int, line.split())
                assert batch == i and answer == [600, 1, 0, 0, 0], line
                if i:
                    samples.append(ns)
            print("clone", engine, kind, "1200 ns", samples, "median", median(samples))
