"""Inspect the paired calls, compare schedules and observe native threads."""
from pathlib import Path
import os
import re
import select
import subprocess
import time

from oracle import Position, delivery_log, report

FIX = Path(__file__).resolve().parent / "fixtures"


def inspect(ir):
    lines = ir.read_text().splitlines()
    assert lines[0] == "valvalia-ir 1"
    owner, pairs = "", []
    for i, line in enumerate(lines):
        if line.startswith("fn "):
            owner = line
        if line.endswith(" par") and "$std::slice::visit_chunks<" in owner:
            calls = [re.fullmatch(r"@\d+:\d+ call \d+ (\d+)(?: \d+)*", x)
                     for x in lines[i + 1:i + 3]]
            assert all(calls) and calls[0][1] == calls[1][1]
            pairs.append((i + 1, calls[0][1]))
    assert pairs and any('fn "$std::slice::par_for_each<' in s for s in lines)
    print("paired calls in visit_chunks (IR row, callee)", pairs)


def observations(rows, reverse):
    """Check conservation of per-worker costs separately from chess answers."""
    stats = []
    groups = []
    for row in rows:
        if row.startswith("round "):
            assert len(stats) in (0, 3)
            stats = [row.split()]
            groups.append(stats)
        elif row.startswith("worker "):
            stats.append(row.split())
    assert len(groups) == 6
    for i, group in enumerate(groups):
        total, first, second = group
        assert tuple(map(int, total[1:3])) == [(3, 1), (3, 2), (4, 1), (4, 2), (5, 1), (5, 1)][i]
        for worker, row in enumerate((first, second)):
            lane = worker ^ int(reverse)
            assert row[:5] == ["worker", str(worker), "lane", str(lane), "roots"]
            assert int(row[5]) == (2 if i < 4 else 1) - lane
        for field in ("nodes", "cutoffs", "hits", "collisions"):
            values = [int(r[r.index(field) + 1]) for r in group]
            assert values[0] == sum(values[1:]) + (field == "nodes")
    assert groups[0][0][4] == "4" and groups[1][0][4] == "13"
    assert int(groups[3][0][8]) > 0 and int(groups[3][0][4]) < 13
    assert groups[5][0][8] == "1"


def predictions(script):
    return "".join(s + "\n" for s in delivery_log(script))


def schedules(run, verify, cmd, rust):
    total = 0
    for case in ["workers", "replacement", "deliveries", "continuation"]:
        script = (FIX / f"{case}.in").read_text()
        expected = predictions(script)
        for reverse in [False, True]:
            order = "schedule reverse\n" if reverse else "schedule normal\n"
            reference = None
            for mode, width in [("serial", 1), ("paired", 1), ("paired", 2)]:
                head = f"dispatch {mode}\n" + order
                data = head + script
                witness = run([rust], data)
                got = run(cmd + ["--grant", f"threads={width}"], data)
                assert witness == got and got.startswith(head), (case, witness, got)
                body = got[len(head):]
                if reference is None:
                    reference = body
                assert body == reference
                rows = body.splitlines(True)
                if case == "workers":
                    observations(rows, reverse)
                    rows = [r for r in rows if not r.startswith(("worker ", "round "))]
                verify(case, expected, "".join(rows))
                total += len(rows)
    print("24 schedules complete, two assignments, serial and paired grants 1/2")
    return total


def dialogue(exe):
    """Require an answer while the input pipe remains open."""
    fen = "7k/8/6K1/8/8/8/8/8 b - - 0 1"
    b = Position.parse(fen)
    lines = 0
    with subprocess.Popen([exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          bufsize=0) as proc:
        def request(command, answer):
            nonlocal lines
            proc.stdin.write(command)
            output = b""
            wanted = (answer + "\n").encode()
            while len(output) < len(wanted):
                assert select.select([proc.stdout], [], [], 3)[0], "no reply before EOF"
                part = os.read(proc.stdout.fileno(), 4096)
                assert part
                output += part
            assert output == wanted, (output, wanted)
            lines += output.count(b"\n")
        try:
            proc.stdin.write(b"posi")
            request(b"tion " + fen.encode() + b"\r\n", fen)
            request(b"hold 1\n", "held 0 2 1")
            request(b"bad\xff\n", "error 3 utf8")
            request(b"submit 0\n", "publish 2 1\n" + report(b, 1))
            request(b"go 2\n", report(b, 1) + "\n" + report(b, 2))
            proc.stdin.close()
            assert proc.wait(timeout=3) == 0 and proc.stdout.read() == b""
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    return lines


def sample(run, verify, work, compiler, ir, width):
    # Sample the built program itself. The CLI and the compiler process
    # would not establish the number of threads in the emitted executable.
    exe = work / f"sample-{width}"
    run([compiler, "build", ir, "--no-store", "--library-dir", compiler.parent / "library",
         "--grant", "input", "--grant", "out", "--grant", f"threads={width}", "-o", exe])
    fen = "7k/8/8/8/8/8/8/K7 w - - 0 1"
    root = Position.parse(fen)
    rounds = 200
    data = f"position {fen}\n" + "go 2\n" * rounds
    answer = "".join(report(root, d) + "\n" for d in (1, 2))
    expected = fen + "\n" + answer * rounds
    src = work / "sample.in"
    dst = work / "sample.out"
    src.write_text(data)
    counts = []
    with src.open() as stdin, dst.open("w") as stdout:
        with subprocess.Popen([exe], stdin=stdin, stdout=stdout) as child:
            status = Path(f"/proc/{child.pid}/status")
            deadline = time.monotonic() + 30
            try:
                while child.poll() is None:
                    if time.monotonic() >= deadline:
                        raise TimeoutError("native sampler")
                    try:
                        for line in status.read_text().splitlines():
                            if line.startswith("Threads:"):
                                counts.append(int(line.split()[1]))
                    except (FileNotFoundError, ProcessLookupError):
                        break
                    time.sleep(0.0002)
                assert child.wait(timeout=2) == 0
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait()
    verify(f"sample-{width}", expected, dst.read_text())
    assert counts and max(counts) <= width
    print(f"native grant {width}, {rounds} searches, {len(counts)} samples, "
          f"peak {max(counts)}, two threads in {counts.count(2)} samples")
    return len(expected.splitlines()) + dialogue(exe)


def check(run, verify, work, compiler, ir, engine, cmd, rust):
    inspect(ir)
    count = schedules(run, verify, cmd, rust)
    if engine == "native":
        for width in (1, 2):
            count += sample(run, verify, work, compiler, ir, width)
    return count
