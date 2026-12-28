"""Reproducible first-match latency. No timing threshold in the check."""
import os
from pathlib import Path
import re
import subprocess
import statistics
import tempfile


# Maximum expected width follows from the inserted records and the next
# delimiter. Check every end in that window rather than scanning a suffix
# a million times. None of these patterns has an end assertion.
PATTERNS = [
    (b"^INFO", 4),
    (b"(WARN|BUG)", 4),
    (b"ticket-[0-9]{3}", 10),
    (b"a+b", 5),
    (b"ERR|ERROR", 5),
]


def corpus():
    data = bytearray(b"INFO 200 ok     " * 65536)
    assert len(data) == 1 << 20
    for pos, token in [
        (32, b"a" * 288 + b"!"),
        (512, b"WARN"),
        (1024, b"ticket-931"),
        (1536, b"aaaab"),
        (8192, b"ERROR"),
    ]:
        data[pos:pos + len(token)] = token
    return bytes(data)


def expected(pattern, data, width):
    at = re.search(pattern, data).start()
    rx = re.compile(pattern)
    for end in range(at + width, at - 1, -1):
        if rx.fullmatch(data, at, end):
            return f"{at}-{end}"
    raise AssertionError(pattern)


def measure(engine, source, root):
    data = corpus()
    repeats = 7 if engine == "native" else 1
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        (Path(tmp) / "corpus").write_bytes(data)
        command = [os.environ["VALVALIA_COMPILER"], "run", source, "--engine", engine,
                   "--grant", "files=" + tmp, "--grant", "args", "--grant", "out",
                   "--grant", "clock", "--", *([p.decode() for p, _ in PATTERNS] * repeats)]
        raw = subprocess.check_output(command, timeout=600)
    rows = raw.decode().splitlines()
    if len(rows) != repeats * 2 * len(PATTERNS):
        raise AssertionError(rows)
    for i, (pattern, width) in enumerate(PATTERNS):
        want = expected(pattern, data, width)
        times = [[], []]
        for sample in range(repeats):
            at = 2 * (sample * len(PATTERNS) + i)
            for j, line in enumerate(rows[at:at+2]):
                result, ns = line.split()
                if result != want or int(ns) < 0:
                    raise AssertionError((pattern, want, line))
                times[j].append(int(ns))
        sim, dfa = map(statistics.median, times)
        print(f"{engine} {pattern.decode()} {want} sim_ns={sim} dfa_ns={dfa} "
              f"dfa/sim={dfa / max(1, sim):.3f}", flush=True)
    return 2 * len(PATTERNS)


if __name__ == "__main__":
    import sys
    here = Path(__file__).resolve().parent
    target = Path("target")
    target.mkdir(exist_ok=True)
    count = measure(sys.argv[1], here / "bench.vva", target)
    print(f"complete {count}/{2 * len(PATTERNS)}")
