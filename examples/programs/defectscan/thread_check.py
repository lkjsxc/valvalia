"""The same checked IR supplies all three explicit thread grants."""
from hashlib import sha256
import os
import re
import subprocess
import tempfile
import time

from cross_check import build, fixture, wide
from metrics import counters
from oracle import replies

MODES = ("joined", "reverse", "shuffle")


def paired(ir):
    image = ir.read_bytes()
    functions = set()
    for block in image.decode().split("\nfn ")[1:]:
        header = block.splitlines()[0]
        if header.startswith('"$std::slice::visit_chunks<') and re.search(
                r"^@\d+:\d+ par$", block, re.M):
            functions.add(header)
    if len(functions) != 2:
        raise AssertionError(f"expected paired gather and install, got {functions}")
    print("paired calls", *sorted(functions), "IR SHA-256", sha256(image).hexdigest())


def track():
    # The same pixel at x=7 keeps (0,7) as its key. Three scratches to its
    # left start later and vanish. The original then crosses all three cuts.
    rows = [left + "#.........." for left in [
        ".......", "#......", "#.#....", "#.#.#..", "..#....", "......."]]
    rows.extend([".......###########", ".................#", "." * 18])
    return rows


def variants():
    yield from wide()
    for rule in (4, 8):
        yield track(), rule, [8, 11, 14]
        yield track(), rule, []
        yield ["#....."] * 3 + ["#....#", ".....#"], rule, [1, 3, 5]
        yield ["#.#.", ".#.#", "#.#.", "....", "####"], rule, [1, 2, 3]
        yield ["#..#", "....", "....", "....", "#..#"], rule, [2]
        yield ["........"] * 3, rule, [1, 6, 7]


def sample(command, root, grant, same):
    # Repeated stripes give each worker real work, then one bridge keeps
    # the output small. Use files so a full pipe cannot stall the child.
    rows = ["#." * 512] * 16 + ["#" * 1024]
    unit = "\n".join(["1024 4 256,512,768 shuffle", *rows, "end", ""]).encode()
    answer = "".join(replies(rows, 4)).encode()
    repeats = 96
    with tempfile.TemporaryFile(dir=root) as source, tempfile.TemporaryFile(dir=root) as output:
        source.write(unit * repeats)
        source.seek(0)
        with subprocess.Popen(command, stdin=source, stdout=output) as proc:
            peak = status_peak = samples = 0
            deadline = time.monotonic() + 40
            try:
                while proc.poll() is None:
                    if time.monotonic() >= deadline:
                        raise subprocess.TimeoutExpired(command, 40)
                    try:
                        peak = max(peak, len(os.listdir(f"/proc/{proc.pid}/task")))
                        with open(f"/proc/{proc.pid}/status") as state:
                            for line in state:
                                if line.startswith("Threads:"):
                                    status_peak = max(status_peak, int(line.split()[1]))
                                    break
                    except FileNotFoundError:
                        break
                    samples += 1
                    time.sleep(0.00025)
                if proc.wait(timeout=2):
                    raise subprocess.CalledProcessError(proc.returncode, command)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
        output.seek(0)
        same("sampled native workload", output.read(), answer * repeats)
    print(f"threads={grant} native peak Linux tasks {peak}, status {status_peak} in {samples} samples over {repeats} rolls")


def compare(check, here, call, same):
    paired(check.root / "main.vvair")
    limits = fixture(check, here, "limits", "limits-reader", ["--grant", "input", "--grant", "out"])
    same("row limit", call(limits, b"#\nend\n.\n"), b"last 999999999 end ok limit 1000000000 0\n")
    check.count += 3
    shutdown = fixture(check, here, "shutdown", "drop", ["--grant", "input", "--grant", "out"])
    same("shutdown", call(shutdown, b"4 8 1,2,3 shuffle\n"), b"retired\n")
    check.refuse_shutdown_drop()
    check.count += 2
    probe = fixture(check, here, "joins", "receipts", ["--grant", "out", "--grant", "threads=4"])
    same("corrupt then restore", call(probe),
         b"4 bad batches, stale receipt, wrong sides rejected, restored row 6 18\n")
    print("batch, receipt and conservation checks rejected six corruptions, passed restored row")
    check.count += 7
    rolls = list(variants())
    data, expected = build(rolls, "serial trace")
    serial = call(check.command, data)
    same("serial prefix walk", serial, expected)
    check.count += len(rolls)
    for y, local in enumerate([0, 1, 2, 3, 1, 0]):
        line = f"key {y} 0 {local} 7 8 0 7\n".encode()
        if line not in serial:
            raise AssertionError(f"lost the original scratch at row {y}")
    data = b"".join(build(rolls, mode + " trace")[0] for mode in MODES)
    tail = b"4 8 1,2,3 shuffle\nend\n5 4 1,3,4 reverse\n#...#\n....#\n...x.\nend\n"
    result = b"end 0 0 0\nrow 0 0\ngroup 0 0 1 0 0 1 1 4\nrow 1 1\nerror 2 3 byte\n"
    stats = answers = b""
    for rule in (4, 8):
        cuts = [8, 11, 14]
        rows = track()
        stats += "\n".join([f"18 {rule} 8,11,14 shuffle stats", *rows, "end", ""]).encode()
        lines = replies(rows, rule)
        lines[-1:-1] = counters(rows, cuts, rule, joined=True)
        answers += "".join(lines).encode()
    for grant in (1, 2, 4):
        command = check.thread_command("main", grant)
        if grant == 4:
            rows = ["#" * 4096, "#" * 4096]
            stats += "\n".join(["4096 8 1,2048,4095 joined stats", *rows, "end", ""]).encode()
            lines = replies(rows, 8)
            lines[-1:-1] = counters(rows, [1, 2048, 4095], 8, joined=True)
            answers += "".join(lines).encode()
            check.count += 1
        actual = call(command, data + stats + tail)
        same(f"threads={grant}", actual, serial * len(MODES) + answers + result)
        check.count += len(rolls) * len(MODES) + 4
        protocol = check.thread_command("delivery", grant, ["--grant", "out"])
        same("stale after join", call(protocol), b"7 rejected, 2 installed, 3 retired\n")
        check.count += 9
        print(f"threads={grant} matched serial replies, prefix keys, counters, abort, retirement and replay")
        if check.engine == "native":
            from pipe_test import interactive
            interactive(command, track(), " 8,11,14 shuffle")
            sample(command, check.root, grant, same)
            check.count += 2
