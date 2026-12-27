"""Compare two exact ledgers. Observe only a direct child running the native image."""
import os
import shutil
import subprocess
import time

from check import HERE, OK, TIMEOUT, replicated, request, run, same, seal, u64
from compare import cas, stamped
from receipts import once_frame


def reject(suite, entry, module, before, after, code):
    root = suite.fresh()
    for path in HERE.glob("*.vva"):
        shutil.copy(path, root)
    source = root / module
    text = source.read_text()
    same(text.count(before), 1)
    line = text[:text.index(before)].count("\n") + 1
    source.write_text(text.replace(before, after))
    result = subprocess.run([suite.compiler, "check", root / entry],
                            capture_output=True, timeout=TIMEOUT)
    errors = result.stderr.decode().splitlines()
    if not result.returncode or not errors or f"{module}:{line}:" not in errors[0] or code not in errors[0]:
        raise AssertionError(errors)
    return errors[0].split(module)[-1]


def history(root, name, start, end, changed):
    frames = {}
    reply = b"*1\r\n" + OK
    for n in range(start, end+1):
        value = (b"!" if n in changed else b"v") + bytes([n])*1024
        raw = request(*cas(n, (n-1, b"SET", b"x", value)))
        frames[n] = once_frame(n, raw, reply)
    image = stamped({b"x": value}, end, [(b"x", end)], raw, reply)
    (root / name).write_bytes(seal(b"CLF\1" + len(image).to_bytes(4, "big")
                                  + bytes([len(frames)]) + image + b"".join(frames.values())))
    return frames


def oracle(reference, follower):
    common = sorted(reference.keys() & follower.keys())
    first = next((n for n in common if reference[n] != follower[n]), 0)
    last = max(follower)
    return (u64(len(common)) + u64(first) + u64(last) + u64(max(reference)-last)
            + b"\1\1x" + u64(last))


def observe(suite, ir, grants, expected):
    image = suite.fresh() / "audit"
    run(suite.compiler, "build", ir, "--no-store", "-o", image, *grants)
    for attempt in range(5):
        with subprocess.Popen([image], stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            try:
                end = time.monotonic() + TIMEOUT
                peak = 1
                while proc.poll() is None:
                    if time.monotonic() > end:
                        raise TimeoutError("audit")
                    try:
                        ids = os.listdir(f"/proc/{proc.pid}/task")
                    except FileNotFoundError:
                        break
                    if len(ids) > peak:
                        peak = len(ids)
                        print("audit native width 2", proc.pid, "tasks", ids, flush=True)
                same(proc.communicate(timeout=TIMEOUT), (expected, b""))
                same(proc.returncode, 0)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(TIMEOUT)
            if peak > 1:
                return
    raise AssertionError("second native task not observed")


def overlap(suite):
    root = replicated(suite)
    reference = history(root, "reference", 5, 36, set())
    left = history(root, "left", 1, 32, {2, 17, 22})
    right = history(root, "right", 8, 36, set())
    expected = oracle(reference, left) + oracle(reference, right)
    ir = suite.emit(HERE / "audit.vva", "audit")
    for width in (1, 2):
        grants = ["--grant", f"root={root}", "--grant", "out", "--grant", "status",
                  "--grant", f"threads={width}"]
        if suite.engine == "native" and width == 2:
            observe(suite, ir, grants, expected)
        else:
            same(run(*suite.command(ir), *grants), expected)
    suite.passed("35.workers", "both widths match sequential overlap, first divergence, versions and pending")
    reason = reject(suite, "audit.vva", "audit.vva", "compare(reference, b, right)",
                    "compare(reference, b, left)", "E_BORROW left.* conflicts with exclusive borrow")
    suite.passed("35.alias", reason)
