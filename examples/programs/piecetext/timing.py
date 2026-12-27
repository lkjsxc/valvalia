"""Measure the engine child directly. Build receipts and complete answers stay separate."""
import os
import signal
import shutil
import statistics
import subprocess
import time
from check import COMPILER, HERE
from probes import FIXTURES


def measured(root, args, data=b""):
    (root/"input").write_bytes(data)
    with (root/"input").open("rb") as src, (root/"output").open("wb") as dst:
        before = time.monotonic_ns()
        with subprocess.Popen(args, stdin=src, stdout=dst) as child:
            def limit(*_):
                child.kill()
            previous = signal.signal(signal.SIGALRM, limit)
            signal.alarm(210)
            try:
                _, status, usage = os.wait4(child.pid, 0)
                child.returncode = os.waitstatus_to_exitcode(status)
            finally:
                signal.alarm(0)
                signal.signal(signal.SIGALRM, previous)
        duration = (time.monotonic_ns()-before)/1e9
    assert child.returncode == 0, (args, child.returncode)
    return (root/"output").read_bytes(), duration, usage.ru_maxrss


def build(root, engine, grants, code, product=True):
    root.mkdir()
    if product:
        for source in HERE.glob("*.vva"):
            shutil.copy(source, root)
        code = (HERE/"main.vva").read_text().split("pub fn main")[0] + code
    path = root/"main.vva"
    path.write_text(code)
    ir = root/"case.vvair"
    _, secs, rss = measured(root, [COMPILER, "ir", path, "-o", ir])
    print("ir", root.name, secs, rss, flush=True)
    options = [arg for grant in grants for arg in ("--grant", grant)]
    if engine == "interpreter":
        return [COMPILER, "run", ir, "--engine", engine, *options]
    binary = root/"case"
    _, secs, rss = measured(root, [COMPILER, "build", ir, "-o", binary, *options])
    print("build", root.name, secs, rss, flush=True)
    return [binary]


def expected(n):
    text = bytes(97+(17+i)%26 for i in range(8*n))
    offsets = []
    for i in range(n):
        a, b = (8*i-1, 8*i+1) if i%2 else (8*i, 8*i)
        offsets.append(a)
        text = text[:a+i%2] + (b"Y" if i%2 else b"X") + text[b+i%2:]
    return ("".join(f"{x} " for x in offsets)+"\n").encode()+text


def times(label, samples):
    print(label, "seconds", samples, "median", statistics.median(samples),
          "range", min(samples), max(samples), flush=True)


def scale(suite, tree):
    root = suite.root/"scale"
    code = (FIXTURES/"fragment.vva").read_text()
    command = build(root, suite.engine, ["input", "out"], code)
    for n in (16, 160):
        want = expected(n)
        print("answer", n, n*8, want.hex(), flush=True)
        # The Python parent may have hashed a large compiler. Its pre-exec
        # high-water mark can swamp the smaller engine in raw wait4 data.
        # Use a separate small launcher for the RSS observation only.
        report = root/"rss"
        memory = subprocess.run(["/usr/bin/time", "-o", report, "-f", "%M", *command],
                                input=bytes([n]), capture_output=True, check=True, timeout=210)
        assert memory.stdout == want
        peak = int(report.read_text())
        samples = []
        for i in range(4):
            result, elapsed, _ = measured(root, command, bytes([n]))
            assert result == want, (n, result[:150], want[:150])
            if i:
                samples.append(elapsed)

        times(f"{suite.engine} {n} RSS KiB {peak}", samples)


def profile(suite, name, source, n=160):
    root = suite.root/name
    code = source.split("    let items = order(proposals(n));")[0]
    code = code.replace("mut out: Stdout", "mut out: Stdout, mut clock: Clock")
    code += (FIXTURES/"profile.vva").read_text()
    command = build(root, suite.engine, ["input", "out", "clock"], code)
    answer, elapsed, peak = measured(root, command, bytes([n]))
    print(suite.engine, name, "profile process", elapsed, peak)
    lines = answer.splitlines()
    assert len(lines) == 18
    samples = []
    for i in range(0, 18, 3):
        assert b"\n".join(lines[i+1:i+3]) == expected(n)
        values = [int(token)/1e9 for token in lines[i].split()]
        assert len(values) == 4
        samples.append(values)
    for phase, series in zip(["ordering", "coordinates", "slicing", "assembly"], zip(*samples[1:])):
        times(name+" "+phase, list(series))


def phases(suite, tree):
    profile(suite, "phases", (FIXTURES/"fragment.vva").read_text())


def reduction(suite, tree):
    original = (FIXTURES/"reduce.vva").read_text()
    other = original.replace("else { find(&widths, offset) }", "else { prefix }")
    assert other != original
    for name, source in [("original", original), ("variant", other)]:
        root = suite.root/name
        command = build(root, suite.engine, ["clock", "out"], source, product=False)
        reply, elapsed, rss = measured(root, command)
        values = [int(x)/1e9 for x in reply.splitlines()]
        assert len(values) == 6
        print(name, "process", elapsed, rss)
        times(name, values[1:])


def layouts():
    original = (FIXTURES/"fragment.vva").read_text()
    uneven = original.replace("for j in 0..8 {", """let begin = 8*i - 2*(i%2);
        let end = 8*(i+1) - 2*((i+1)%2);
        for j in begin..end {""").replace("17 + 8*i + j", "17 + j")
    assert uneven != original
    return [("uniform", original), ("uneven", uneven)]


def prediction(suite, tree):
    for shape, source in layouts():
        assert source.count("positions::locate(") == 1
        fused = (FIXTURES/"fused.vva").read_text() + source.replace("positions::locate(", "fused(")
        for mode, code in [("before", source), ("after", fused)]:
            name = shape+"-"+mode
            profile(suite, name, code)
            if shape == "uniform":
                root = suite.root/(name+"-plain")
                command = build(root, suite.engine, ["input", "out"], code)
                samples = []
                for _ in range(4):
                    answer, elapsed, _ = measured(root, command, bytes([160]))
                    assert answer == expected(160)
                    samples.append(elapsed)
                times(name+" uninstrumented", samples[1:])


def alternate(suite, tree):
    for shape, source in layouts():
        code = source.split("    let items = order(proposals(n));")[0]
        code = code.replace("mut out: Stdout", "mut out: Stdout, mut clock: Clock")
        lookup = source[source.index("fn coordinates("):source.index("fn sliced(")]
        assert lookup.count("positions::locate(") == 1
        single = lookup.replace("fn coordinates(", "fn single_walk(").replace("positions::locate(", "fused(")
        code = single + (FIXTURES/"fused.vva").read_text() + code + (FIXTURES/"alternate.vva").read_text()
        root = suite.root/("alternate-"+shape)
        command = build(root, suite.engine, ["input", "out", "clock"], code)
        reply, elapsed, _ = measured(root, command, bytes([160]))
        lines = reply.splitlines()
        assert len(lines) == 18
        before, after = [], []
        for i in range(9):
            assert lines[2*i+1] == expected(160).splitlines()[0]
            a, b = map(int, lines[2*i].split())
            if i > 0:
                before.append((b if i%2 else a)/1e9)
                after.append((a if i%2 else b)/1e9)
        print(root.name, "process", elapsed, "faster pairs", sum(y < x for x, y in zip(before, after)))
        times(root.name+" before", before)
        times(root.name+" after", after)
