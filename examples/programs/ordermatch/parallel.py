"""Scope, delivery and complete serial equivalence at three thread grants."""
from pathlib import Path
import re
import subprocess
import time

from oracle import answer


def submissions(fixture):
    moving, uneven = fixture("threads")
    for slots in range(1, 5):
        for direction in range(2):
            _, body = uneven.split("|", 1)
            yield f"13 XYZW {slots} 6 {direction} 0|{body}"
            if slots > 1:
                _, body = moving.split("|", 1)
                yield f"13 XYZW {slots} 5 {direction} 11|{body}"
    for record in fixture("moves"):
        yield "13" + record[2:]
    clean, = fixture("accept")
    for fault in [4, 5, 6, 7, 8, 9, 10, 12, 13, 14, 15, 16]:
        yield "13 XY 2 6 1 " + str(fault) + "|" + clean.split("|", 1)[1]
    for fault in range(17, 24):
        yield f"13 XY 2 6 1 {fault}|" + clean.split("|", 1)[1]
    yield "13 XY 2 4 0 24|" + fixture("change")[0].split("|", 1)[1]
    yield "13 X 2 2 1 25|1 N X A B 2 3|2 C X A|M X 1|3 C X A|4 N X A S 1 1"
    for width in (2, 4):
        yield f"13 XYZW {width} 12 1 0|" + fixture("busy")[0].split("|",1)[1]
    for line in fixture("change")[:2]:
        yield line.replace("4 X 1 4 0", "13 XY 2 4 1", 1)
    yield from fixture("journal")
    yield from fixture("places")
    yield "13 X 4 1 1 0|1 C X Q"
    yield "13 X 2 3 0 0"


def verify_ir(run, compiler, main, flags, work):
    path = work / "exchange.vvair"
    run([compiler, "ir", main, *flags, "-o", path])
    ir = path.read_text()
    assert ir.startswith("valvalia-ir 1\n")
    sources = re.findall(r'^source "([^"]+)"', ir, re.M)
    # Numeric callees also count main-file and synthetic declarations
    # without a source index. Collect every name before selecting the sites.
    names = re.findall(r'^fn "([^"]+)"', ir, re.M)
    functions = re.findall(r'^fn "([^"]+)" [^\n]* file (\d+)\n(.*?)^endfn$', ir, re.S | re.M)
    assert any("std::task::update<" in name for name, _, _ in functions)
    targets = {
        "task.vva": ("std::task::spawn<", "std::task::run<"),
        "slice.vva": ("std::slice::visit_chunks<", "std::slice::visit_chunks<"),
    }
    sites = {}
    for name, source, body in functions:
        for match in re.finditer(r"@(\d+):\d+ par\n@\d+:\d+ call \d+ (\d+)[^\n]*\n"
                                 r"@\d+:\d+ call \d+ (\d+)", body):
            file = Path(sources[int(source)]).name
            line, left, right = map(int, match.groups())
            if file in targets:
                caller, callee = targets[file]
                assert caller in name, name
                assert all(callee in names[i] for i in (left, right))
                sites[file] = (line, left, right)
    assert {"task.vva", "slice.vva"} <= sites.keys(), sites
    print("paired IR, line and two callees", sites)


def encode(pairs):
    return ("".join(line + "\n" for line,_ in pairs).encode(),
            "".join(text + ".\n" for _,text in pairs).encode())


def observe(executable, work, pair, width):
    data, expected = encode([pair])
    copies = min(512, 15000000 // len(expected))
    path = work / "repeated-input"
    path.write_bytes(data * copies)
    result = work / "repeated-output"
    peak = 0
    deadline = time.monotonic() + 40
    with path.open("rb") as src, result.open("wb") as dst:
        with subprocess.Popen([executable], stdin=src, stdout=dst) as process:
            tasks = Path(f"/proc/{process.pid}/task")
            try:
                while process.poll() is None:
                    try:
                        peak = max(peak, len(list(tasks.iterdir())))
                    except FileNotFoundError:
                        pass
                    if time.monotonic() > deadline:
                        raise TimeoutError("native sample")
                    time.sleep(0.0001)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
    assert process.returncode == 0 and result.read_bytes() == expected * copies
    assert peak >= 1
    slots = pair[0].split()[2]
    print(f"native grant {width}, {slots} slots, {copies} histories, peak Linux tasks {peak}")


def threaded(cmd, model, engine, run, compare, fixture, flags, work):
    verify_ir(run, cmd[0], cmd[2], flags, work)
    lines = list(submissions(fixture))
    samples = [(line, answer(line)) for line in lines]
    # Use the identical serial dispatch, delivery order, movement and refusal paths.
    serial = [("10" + line[2:], expected) for line, expected in samples]
    for line, why in [
        ("13 X 2 1 0 0|1 N X A B 3 0", "1 range"),
        ("13 XY 4 1 1 0|1 C Z A", "1 symbol"),
        ("13 X 3 2 0 0|1 C X A|M X 2|2 C X B", "2 boundary"),
    ]:
        samples.append((line, "error " + why + "\n"))
        serial.append(("10" + line[2:], "error " + why + "\n"))
    base, expected = encode(serial)
    data, expected_parallel = encode(samples)
    assert expected == expected_parallel
    # Exercise the final record at EOF as well as the LF-terminated serial input.
    data = data[:-1]
    (work / "threads.in").write_bytes(data)
    (work / "threads.expected").write_bytes(expected)
    compare("scoped-rust", run([model], data), expected)
    compare("serial-" + engine, run(cmd, base), expected)
    busy = [p for p in samples if p[0].split("|")[0].endswith(" 12 1 0")]
    assert len(busy) == 2
    for width in (1, 2, 4):
        grant = ["--grant", f"threads={width}"]
        compare(f"{engine}-{width}", run([*cmd, *grant], data), expected)
        if engine == "native":
            exe = work / f"exchange-{width}"
            run([cmd[0], "build", cmd[2], *flags,
                 "--grant", "input", "--grant", "out", *grant, "-o", exe])
            for pair in busy:
                observe(exe, work, pair, width)
        print(f"{engine} grant {width}, {len(samples)} histories, {len(expected)} bytes")
    print(f"complete serial and 3/3 thread grants, {len(samples)} replies each")
