"""Optional Linux x86-64 witness for the eight dense primitives.

Run from the repository root. Only temporary copies are instrumented.
Each feature failure must take the scalar path and pass the arithmetic tests.
"""
import argparse
import ctypes
import math
from pathlib import Path
import re
import struct
import subprocess
import tempfile

# Match through the guard, leaving only the relative branch offsets variable.
# Each CPUID restores RBX from R11 before any branch to the scalar path.
GUARD = rb"".join(
    re.escape(bytes.fromhex(part)) + rb"(.{4})" for part in (
        "4989db b800000000 0fa2 4c89db ba07000000 4839d0 0f82",
        "b801000000 0fa2 4c89db ba0010003c 21d1 4839d1 0f85",
        "b900000000 0f01d0 ba06000000 21d0 4839d0 0f85",
        "b807000000 b900000000 0fa2 ba20000000 21da 4c89db 85d2 0f84",
    )
)
# Exit with a distinctive status on entry, before any vector instruction.
MARK = bytes.fromhex("b83c000000 bf49000000 0f05")


def guards(image, count):
    sites = list(re.finditer(GUARD, image, re.DOTALL))
    if len(sites) != count:
        raise SystemExit(f"expected {count} guards, found {len(sites)}")
    for site in sites:
        targets = {site.end(i) + struct.unpack("<i", site[i])[0] for i in range(1, 5)}
        if len(targets) != 1:
            raise SystemExit("guard branches disagree")
        fallback = targets.pop()
        if fallback <= site.end() + len(MARK) or image[fallback - 8:fallback - 4] != bytes.fromhex("c5f877e9"):
            raise SystemExit("expected fallback after vector loop, vzeroupper and jump")

    return sites


def dispatch(image, expect_vector, directory):
    sites = guards(image, 8)

    def run(data):
        program = directory / "probe"
        program.write_bytes(data)
        program.chmod(0o700)
        return subprocess.run([program], check=False).returncode

    if run(image) != 0:
        raise SystemExit("original failed")
    hits = 0
    for site in sites:
        probe = bytearray(image)
        probe[site.end():site.end() + len(MARK)] = MARK
        status = run(probe)
        if status == 73:
            hits += 1
        elif status != 0:
            raise SystemExit(f"entry at {site.end()} returned {status}")
    if hits not in (0, 8) or (expect_vector and hits != 8):
        raise SystemExit(f"unexpected vector entry count {hits}")

    # Replace only the selected feature read with a zero result. Earlier
    # checks still run. No mutation can enable an unsupported instruction.
    for name, opcode, replacement in (
        ("max leaf", "b800000000 0fa2", "b800000000 31c0"),
        ("leaf 1", "b801000000 0fa2", "b801000000 31c9"),
        ("XCR0", "0f01d0", "31c090"),
        ("leaf 7", "b807000000 b900000000 0fa2", "b807000000 b900000000 31db"),
    ):
        probe = bytearray(image)
        for site in sites:
            start = image.index(bytes.fromhex(opcode), site.start(), site.end())
            new = bytes.fromhex(replacement)
            probe[start:start + len(new)] = new
            probe[site.end():site.end() + len(MARK)] = MARK
        if run(probe) != 0:
            raise SystemExit(f"{name} fallback failed")
    print(f"ok SIMD dispatch, {hits}/8 vector entries, four masked runs passed")


def oracle():
    fma = ctypes.CDLL("libm.so.6").fmaf
    fma.argtypes = [ctypes.c_float] * 3
    fma.restype = ctypes.c_float
    seed = 12345

    def step():
        nonlocal seed
        seed = (seed * 1664525 + 1013904223) & 0xffffffff
        return struct.unpack("<f", struct.pack("<I", seed))[0]

    def encode(fmt, value):
        try:
            return struct.pack(fmt, math.nan if math.isnan(value) else value)
        except OverflowError:
            return struct.pack(fmt, math.copysign(math.inf, value))

    result = bytearray()
    for bits in range(65536):
        x = struct.unpack("<e", struct.pack("<H", bits))[0]
        result += encode("<f", x + 0.0)  # dot adds to positive zero
    for _ in range(512 * 17):
        a, b, c = step(), step(), step()
        result += encode("<f", fma(a, b, c)) + encode("<e", a)
    return result


def arithmetic(compiler, work):
    expected = oracle()
    src = "tests/fixtures/f32/simd-oracle.vva"
    args = [src, "--no-store", "--grant", "output"]
    binary = work / "lanes"
    subprocess.run([compiler, "build", *args, "-o", binary], check=True)
    if subprocess.check_output([binary]) != expected:
        raise SystemExit("native arithmetic mismatch")
    image = bytearray(binary.read_bytes())
    for site in guards(image, 3):
        # CPUID leaf zero reports no further leaves.
        image[site.start() + 8:site.start() + 10] = bytes.fromhex("31c0")
    binary.write_bytes(image)
    if subprocess.check_output([binary]) != expected:
        raise SystemExit("scalar arithmetic mismatch")
    if subprocess.check_output([compiler, "run", *args, "--engine", "interpreter"]) != expected:
        raise SystemExit("interpreter arithmetic mismatch")
    print("ok 65536 half dot products, 8704 fused operations and 8704 narrowings on three runs")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--expect-vector", action="store_true")
    options = parser.parse_args()
    with tempfile.TemporaryDirectory(dir="target") as tmp:
        directory = Path(tmp).resolve()
        program = directory / "simd"
        subprocess.run([options.compiler, "build", "tests/conformance/f32/simd.vva",
                        "--no-store", "-o", program], check=True)
        dispatch(program.read_bytes(), options.expect_vector, directory)
        arithmetic(options.compiler, directory)
