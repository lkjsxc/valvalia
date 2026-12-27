"""Serial measurements of fresh engine processes. Keep build and validation outside the timer."""
import hashlib
import json
import os
import socket
import statistics
import subprocess
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMPILER = os.environ["VALVALIA_COMPILER"]
TIMEOUT = int(os.environ.get("VALVALIA_MILL_TEST_SECONDS", "90"))
SEED = 17
BASE = 3


def executable(root, engine, source, *grants):
    args = [part for grant in grants for part in ("--grant", grant)]
    ir = root / (source.stem + ".vvair")
    start = time.monotonic()
    subprocess.run([COMPILER, "ir", source, "--no-store", "-o", ir], check=True, timeout=TIMEOUT)
    if engine == "native":
        elf = root / source.stem
        subprocess.run([COMPILER, "build", ir, "--no-store", "-o", elf, *args], check=True, timeout=TIMEOUT)
        argv = [elf]
    else:
        argv = [COMPILER, "run", ir, "--no-store", "--engine", engine, *args]
    print(f"build {source.name} {engine} seconds={time.monotonic()-start:.6f}", flush=True)
    return argv


def process(root, argv, data):
    # File-backed streams avoid blocking on a full output pipe. wait4 gives
    # Linux ru_maxrss for this child instead of a maximum over prior cases.
    (root / "stdin").write_bytes(data)
    with (root / "stdin").open("rb") as inp, (root / "stdout").open("wb") as out, (root / "stderr").open("wb") as err:
        start = time.monotonic()
        with subprocess.Popen(argv, stdin=inp, stdout=out, stderr=err) as child:
            try:
                while True:
                    pid, status, usage = os.wait4(child.pid, os.WNOHANG)
                    if pid:
                        child.returncode = os.waitstatus_to_exitcode(status)
                        break
                    if time.monotonic() - start > TIMEOUT:
                        raise TimeoutError(argv)
                    time.sleep(.0005)
            finally:
                if child.returncode is None:
                    child.kill()
        elapsed = time.monotonic() - start
    errors = (root / "stderr").read_bytes()
    assert child.returncode == 0 and not errors, (child.returncode, errors)
    return (root / "stdout").read_bytes(), elapsed, usage.ru_maxrss


def summary(label, samples):
    median = statistics.median(samples)
    print(f"{label} median={median:.9f} min={min(samples):.9f} max={max(samples):.9f}", flush=True)


def diamonds(count):
    rows = []
    for i in range(count):
        k = f"{i:02d}"
        rows.extend([f"a{k} a{k} copy - s{k}", f"b{k} b{k} copy - @a{k}",
                     f"c{k} c{k} copy - @a{k}", f"d{k} d{k} join - @b{k} @c{k}"])
    return "build *\n" + "\n".join(rows) + "\n"


def scale(suite, clean, snapshot):
    print("scale", socket.gethostname(), suite.engine, "seed", SEED, flush=True)
    suite.reset()
    argv = executable(suite.root, suite.engine, HERE / "main.vva",
                      f"src={suite.src}", f"work={suite.work}", "input", "out")
    for count in (BASE, 10 * BASE):
        suite.reset()
        text = diamonds(count)
        data = text.encode()
        samples = []
        for turn in range(6):
            phase = min(turn, 4)
            files = {f"s{i:02d}": bytes([SEED + i + (phase % 2 if i % 3 == 0 else 0)]) for i in range(count)}
            for name, value in files.items():
                suite.put(name, value)
            order, outputs = clean(text, files)
            generation = phase + 1
            log = []
            for name in order:
                dirty = int(name[1:]) % 3 == 0 and turn < 5
                action = "run" if turn == 0 or dirty else "hit"
                reason = "cold" if not turn else "inputs" if dirty else "exact"
                log.append(f"{action} {name} {reason}\n")
            expected = ("".join(log) + f"generation {generation}\n").encode()
            got, seconds, rss = process(suite.root, argv, data)
            assert got == expected, (got, expected)
            assert (suite.work / "current").read_bytes() == bytes([generation])
            assert snapshot(suite.active("files")) == outputs
            answer = got + json.dumps({k: v.hex() for k, v in outputs.items()}, sort_keys=True).encode()
            print(f"scale actions={len(order)} bytes={len(data)+count} turn={turn} seconds={seconds:.6f} "
                  f"KiB={rss} answer={hashlib.sha256(answer).hexdigest()}", flush=True)
            if 2 <= turn <= 4:
                samples.append(seconds)
            suite.passed()
        summary(f"scale {count * 4}", samples)
    suite.reset()


def frontier(suite, label, literal=False):
    root = suite.root / label
    root.mkdir()
    for name in ("manifest", "error", "graph", "depfile", "dependency", "local", "recipe", "record", "encoding"):
        text = (HERE / (name + ".vva")).read_text()
        if literal and name == "depfile":
            text = pattern(text)
        if name == "graph":
            assert text.count("fn ready(") == 1
            text = text.replace("fn ready(", "pub fn ready(")
        (root / (name + ".vva")).write_text(text)
    source = root / "frontier.vva"
    source.write_bytes((HERE / "fixtures" / source.name).read_bytes())
    return executable(root, suite.engine, source, "input", "out", "clock")


def timings(suite, argv, label, text, clean):
    names, rules, sources = [], [], {}
    scan = 0
    for line in text.splitlines()[1:]:
        name, _, _, _, *inputs = line.split()
        names.append(name)
        deps = [x.removeprefix("@") for x in inputs]
        sources.update({x: bytes([SEED]) for x in inputs if not x.startswith("@")})
        rules.append(name + ": " + " ".join(deps))
        scan += len(name) + sum(map(len, deps))
    order, files = clean(text, sources)
    expected = [scan, len(names), sum(map(len, files.values())), *(names.index(x) for x in order)]
    data = (text + "\n" + "\n".join(rules) + "\n").encode()
    got, seconds, rss = process(suite.root, argv, data)
    rows = [list(map(int, line.split())) for line in got.splitlines()]
    assert len(rows) == 4 and all(row[4:] == expected for row in rows), (rows, expected)
    print(f"{label} bytes={len(data)} wall={seconds:.6f} KiB={rss} answer={expected}", flush=True)
    for i, name in enumerate(("scan", "walk", "ready", "cache")):
        ns = [row[i] for row in rows]
        summary(f"{label} {name} ns={ns}", [v / 1e9 for v in ns[1:]])
        suite.passed()


def phases(suite, clean):
    argv = frontier(suite, "profile")
    for count in (BASE, BASE * 10):
        timings(suite, argv, f"diamond {4 * count}", diamonds(count), clean)


def pattern(text):
    assert text.count("split('/')") == 1
    return text.replace("split('/')", 'split("/")')


def split_cost(suite):
    paths = ["a00", "src/lib.h", "generated/cache/index.bin", "x//y/"]
    expected = 64 * sum(1 + len(p) ** 2 for path in paths for p in path.split("/"))
    case = (HERE / "fixtures" / "split.vva").read_text()
    for name, code in (("char", case), ("literal", pattern(case))):
        source = suite.root / (name + ".vva")
        source.write_text(code)
        argv = executable(suite.root, suite.engine, source, "clock", "out")
        got, seconds, rss = process(suite.root, argv, b"")
        rows = [list(map(int, line.split())) for line in got.splitlines()]
        assert len(rows) == 6 and all(row[1:] == [expected] for row in rows), rows
        ns = [row[0] for row in rows]
        print(f"{name} wall={seconds:.6f} KiB={rss} answer={expected}", flush=True)
        summary(f"{name} ns={ns}", [v / 1e9 for v in ns[1:]])
        suite.passed()


def prediction(suite, clean):
    # Every branch consumes the shared copy and a different nested path.
    fan = "build *\na00 a00 copy - shared/src/base.h\n" + "".join(
        f"d{i:03d} d{i:03d} join - @a00 generated/lib/{i:03d}/item.h\n"
        for i in range(1, 4 * BASE * 10))
    for name, literal in (("original", False), ("variant", True)):
        argv = frontier(suite, name, literal)
        for count in (BASE, BASE * 10):
            timings(suite, argv, f"{name} diamond {count * 4}", diamonds(count), clean)
        timings(suite, argv, f"{name} fan 120", fan, clean)
