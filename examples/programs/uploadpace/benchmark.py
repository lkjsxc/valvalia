"""Measure decisions and check the resulting ledger separately."""
from collections import defaultdict
from pathlib import Path
from statistics import median

import oracle

HERE = Path(__file__).resolve().parent


def rows(repeats=3):
    lines = (HERE / "fixtures/speed.txt").read_text().splitlines()
    for turn in range(repeats):
        modes = ("byte", "rounds") if turn % 2 == 0 else ("rounds", "byte")
        for line in lines:
            name, args = line.split(" ", 1)
            expected = oracle.answer("ledger " + args)
            for mode in modes:
                yield (name, mode), f"{mode} {args}", expected


def read(tool, data, samples):
    times = defaultdict(list)
    counters = {}
    replies = data.decode().split(".\n")
    assert replies.pop() == ""
    for raw, (key, _, expected) in zip(replies, samples, strict=True):
        header, ledger = raw.split("\n", 1)
        assert ledger == expected, (tool, key)
        tag, elapsed, *counts = header.split()
        amounts = tuple(map(int, counts))
        assert tag == "sample" and int(elapsed) > 0 and len(amounts) == 4
        sent = int(expected.splitlines()[-1].split()[1])
        assert amounts[0] == sent and amounts[3] > 0
        assert (amounts[2] > 0) == (key[1] == "rounds")
        assert counters.setdefault(key, amounts) == amounts
        times[key].append(int(elapsed))
    for key, values in times.items():
        print("speed", tool, *key, int(median(values)), *counters[key], "raw", *values)
    return counters


def verify(engine, model, compiler, flags, run):
    samples = list(rows())
    assert len(samples) == 18
    data = "".join(line + "\n" for _, line, _ in samples).encode()
    rust = read("rust", run([model], data), samples)
    cmd = [compiler, "run", HERE / "profile.vva", *flags, "--engine", engine,
           "--grant", "input", "--grant", "out", "--grant", "clock"]
    actual = read(engine, run(cmd, data), samples)
    assert actual == rust
    small = [compiler, "run", HERE / "probes/scan.vva", *flags, "--engine", engine,
             "--grant", "out", "--grant", "clock"]
    scan = run(small).decode().strip()
    assert scan.startswith("scan 2385 ") and int(scan.split()[2]) > 0
    print("reduced", engine, scan)
    print("timings checked", engine, "18/18 schedules and 1/1 scan")
