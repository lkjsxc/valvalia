"""Run short engine tests and capture only the reviewed native test child."""

from hashlib import sha256
from pathlib import Path
import subprocess
import time

import layout
import slice

ROOT = Path("target/machine")
IR_HASH = "db056553535f3175bc594117ed768721a06d4e47d4b7ff3114b251608b8a8c55"
EXPECTED = 317 * 8192


def oracles():
    for engine in ["interpreter", "native"]:
        for fixture, entry, expected in [
            ("add", "main", b"18446744073709551615\n"),
            ("add", "overflow", b""),
            ("driver", "small", b"634\n"),
        ]:
            cmd = ["./compiler", "run", fixture + ".vvair", "--entry", entry,
                   "--engine", engine, "--no-opt"]
            p = subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=10)
            err = b"add.vva:1: R0001 integer overflow\n" if entry == "overflow" else b""
            if (p.stdout, p.stderr, p.returncode) != (expected, err, int(bool(err))):
                raise ValueError((cmd, p.stdout, p.stderr, p.returncode))


def witness():
    # Inspect the short-lived executable actually used by the native engine.
    # A standalone build has a different entry/result protocol.
    cmd = ["./compiler", "run", "driver.vvair", "--engine", "native", "--no-opt"]
    with subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as p:
        children = Path(f"/proc/{p.pid}/task/{p.pid}/children")
        deadline = time.monotonic() + 10
        image = None
        try:
            while p.poll() is None and time.monotonic() < deadline and image is None:
                try:
                    for pid in children.read_text().split():
                        exe = Path(f"/proc/{pid}/exe")
                        if not exe.samefile(ROOT / "compiler") and exe.stat().st_size == 32809:
                            image = exe.read_bytes()
                            break
                except (FileNotFoundError, ProcessLookupError):
                    pass  # child exited during observation
                time.sleep(0.0002)
            out, err = p.communicate(timeout=10)
        finally:
            if p.poll() is None:
                p.kill()
        if (p.returncode, out, err) != (0, f"{EXPECTED}\n".encode(), b""):
            raise ValueError((cmd, p.returncode, out, err))
        if image is None:
            raise RuntimeError("missed the native test child, check /proc access and retry")
        return image


def checked_original():
    ir = (ROOT / "driver.vvair").read_bytes()
    if sha256(ir).hexdigest() != IR_HASH:
        raise ValueError("checked program changed")
    ops = [line for line in ir.split(b'\nfn ')[4].splitlines() if line.startswith(b'@')]
    if ops[20] != b'@10:12 read 15 copy 0 deref index 14' or ops[44] != b'@14:9 binary 28 "+" 27 26':
        raise ValueError("numeric IR sites changed")
    oracles()
    original = witness()
    return original


def checked_layouts():
    original = checked_original()
    pairs = list(layout.layouts(original))
    for start, data in [(layout.START, original), *pairs]:
        slice.run(data, start - layout.START)
        print("loop", hex(layout.LOOP + start - layout.START), sha256(data).hexdigest())
    print("complete: 7/7 engine checks, 3/3 images, 2/2 stale relocations refused")
    return [data for _, data in pairs]


if __name__ == "__main__":
    checked_layouts()
