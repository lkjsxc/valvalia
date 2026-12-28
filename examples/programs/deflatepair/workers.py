"""Verify ordered batch publication and observe the native worker."""
from pathlib import Path
import os
import struct
import subprocess
import tempfile
import time
import zlib

PARTS = [b"", b"frog "*12, bytes(range(48)), b"", b"green"*37]
MODES = ("stored", "fixed", "dynamic", "auto")


def frame(parts):
    return b"".join(struct.pack("<I", len(data)) + data for data in parts)


def members(data):
    result = []
    pos = 0
    while pos < len(data):
        n, = struct.unpack_from("<I", data, pos)
        pos += 4
        assert n <= len(data) - pos
        result.append(data[pos:pos+n])
        pos += n
    return result


def requests():
    for mode in MODES:
        for raw in PARTS:
            yield f"zip {raw.hex() or '-'} {mode}", raw.hex() or "-"
        for kind in ("serial", "batch"):
            yield f"{kind} {frame(PARTS).hex()} {mode} 300000", "ordered"
    packed = frame([zlib.compress(d) for d in PARTS]).hex()
    n = len(frame(PARTS))
    for kind in ("serial", "batch"):
        yield f"{kind} {packed} decode {n}", frame(PARTS).hex()
        yield f"{kind} {packed} decode {n-1}", "err batch-limit 4"
    yield "batch - auto 0", "-"
    yield "batch 00000000 auto 12", frame([bytes.fromhex("7801030000000001")]).hex()
    yield "batch 00000000 auto 11", "err batch-limit 0"
    yield "batch 0000 auto 10", "err prefix 0"
    yield "batch ffffffff auto 10", "err member-size 4"
    yield "batch " + "00000000"*129 + " fixed 300000", "err members 128"
    bad = frame([zlib.compress(b"A"), b"X", b"Y", zlib.compress(b"C")])
    yield f"batch {bad.hex()} decode 100", "err member 1"


def ordered(responses, run, model):
    for mode in MODES:
        raw = frame(PARTS).hex()
        expected = [bytes.fromhex(responses[f"zip {p.hex() or '-'} {mode}"]) for p in PARTS]
        for kind in ("serial", "batch"):
            packed = bytes.fromhex(responses[f"{kind} {raw} {mode} 300000"])
            assert members(packed) == expected
        data = "".join(f"unzip {m.hex()} 131072 1\n" for m in expected)
        assert run([model], data.encode()).decode().splitlines() == [p.hex() or "-" for p in PARTS]


def observe(compiler, root, run):
    # Sample task IDs belonging only to this freshly built executable.
    # An extra CPU grant by itself does not establish that Linux ran a worker.
    program = root / "worker"
    run([compiler, "build", Path(__file__).with_name("main.vva"), "--no-store",
         "--grant", "input", "--grant", "out", "--grant", "threads=2",
         "-o", program], b"")
    parts = [bytes(range(251))*64, bytes(range(241))*65]
    batch = f"batch {frame(parts).hex()} dynamic 300000\n".encode()
    with tempfile.TemporaryFile(dir=root) as src, tempfile.TemporaryFile(dir=root) as dst:
        src.write(batch * 16)
        src.seek(0)
        with subprocess.Popen([program], stdin=src, stdout=dst) as proc:
            deadline = time.monotonic() + 30
            peak = 0
            try:
                while proc.poll() is None and time.monotonic() < deadline:
                    try:
                        peak = max(peak, len(os.listdir(f"/proc/{proc.pid}/task")))
                    except FileNotFoundError:
                        break
                    if peak >= 2:
                        break
                assert proc.wait(timeout=30) == 0
            finally:
                if proc.poll() is None:
                    proc.kill()
            dst.seek(0)
            replies = dst.read().splitlines()
    assert len(replies) == 16
    for reply in replies:
        streams = members(bytes.fromhex(reply.decode()))
        assert [zlib.decompress(s) for s in streams] == parts
    assert peak >= 2, peak
    print(f"WORKERS observed {peak} native tasks and verified 32 members", flush=True)
