"""Optional Linux x86-64 witness for dense slice primitives.

Run from the repository root. Only temporary copies are instrumented.
Each feature failure must take the scalar path and pass the arithmetic tests.
"""
import argparse
import ctypes
import hashlib
import math
from pathlib import Path
import re
import struct
import subprocess
import tempfile

# Linux entry probes once, before it stores the AVX2 bit at [r12+232].
PROBE = rb"".join(
    re.escape(bytes.fromhex(part)) + rb"(.{4})" for part in (
        "b800000000 0fa2 ba07000000 4839d0 0f82",
        "b801000000 0fa2 ba0010003c 21d1 4839d1 0f85",
        "b900000000 0f01d0 ba06000000 21d0 4839d0 0f85",
    )
) + re.escape(bytes.fromhex("b807000000 b900000000 0fa2 ba20000000 21da 49899424e8000000"))
GUARD = re.escape(bytes.fromhex("498b8424e8000000 85c0 0f84")) + rb"(.{4})"
# Exit with a distinctive status on entry, before any vector instruction.
MARK = bytes.fromhex("b83c000000 bf49000000 0f05")


def guards(image, count):
    probes = list(re.finditer(PROBE, image, re.DOTALL))
    if len(probes) != 1:
        raise SystemExit(f"expected a single startup probe, found {len(probes)}")
    probe = probes[0]
    if any(probe.end(i) + struct.unpack("<i", probe[i])[0] != probe.end() for i in range(1, 4)):
        raise SystemExit("probe failure must skip the feature store")
    sites = list(re.finditer(GUARD, image, re.DOTALL))
    if len(sites) != count:
        raise SystemExit(f"expected {count} guards, found {len(sites)}")
    for site in sites:
        fallback = site.end() + struct.unpack("<i", site[1])[0]
        if fallback <= site.end() + len(MARK) or image[fallback - 8:fallback - 4] != bytes.fromhex("c5f877e9"):
            raise SystemExit("expected fallback after vector loop, vzeroupper and jump")

    return probe, sites


def dispatch(image, expect_vector, directory):
    startup, sites = guards(image, 8)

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
        start = image.index(bytes.fromhex(opcode), startup.start(), startup.end())
        new = bytes.fromhex(replacement)
        probe[start:start + len(new)] = new
        for site in sites:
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


def byte_oracle():
    """Independent scalar products and instrumented block counts, in fixture order."""
    def signed(x):
        return (x & 127) - (x & 128)

    raw = bytearray()
    counts = {4: bytearray(), 8: bytearray()}
    hits = {4: 0, 8: 0}

    def append(a, s, b):
        for left in (a, s):
            n = min(len(left), len(b))
            total = sum(x * y for x, y in zip(left, b))
            raw.extend(struct.pack("<i", total))
            tail = sum(left[i] * b[i] for i in range(n - n % 4, n))
            # A marked block contributes four -1 lanes, even for MOVD.
            for width, blocks in ((8, n // 8), (4, n % 8 // 4)):
                hits[width] += blocks
                counts[width].extend(struct.pack("<i", tail - 4 * blocks))

    for x in range(256):
        for y in range(256):
            append([x, 255, 255, 128], [signed(x), -1, -1, -128], [signed(y), 127, 127, -128])
    append([255] * 65537, [-128] * 65537, [127] * 65536)
    append([255] * 65536, [-128] * 65536, [-128] * 65537)
    a, s, b = [], [], []
    state = 12345
    for _ in range(65537):
        state = (1664525 * state + 1013904223) % (1 << 32)
        a.append(state >> 24)
        s.append(signed(state >> 16))
        b.append(signed(state >> 8))
    for n in [*range(32), 1023, 1024, 4097, 8194, 16387, 32772, 65533, 65534, 65535, 65536]:
        append(a[1:n+1], s[1:n+1], b[1:n+1])
    return raw, counts, hits


def byte_dots(compiler, work):
    expected, counts, hits = byte_oracle()
    binary = work / "dots"
    src = "tests/fixtures/f32/byte-dots.vva"
    args = [src, "--no-store", "--grant", "output"]
    subprocess.run([compiler, "build", *args, "-o", binary], check=True)
    if subprocess.check_output([binary]) != expected:
        raise SystemExit("native byte dot mismatch")
    if subprocess.check_output([compiler, "run", *args, "--engine", "interpreter"]) != expected:
        raise SystemExit("interpreter byte dot mismatch")
    print(f"ok {len(expected) // 4} byte dots {hashlib.sha256(expected).hexdigest()}")
    for width, data in counts.items():
        print(f"{hits[width]} expected {width}-byte blocks {hashlib.sha256(data).hexdigest()}")


def arithmetic(compiler, work):
    expected = oracle()
    src = "tests/fixtures/f32/simd-oracle.vva"
    args = [src, "--no-store", "--grant", "output"]
    binary = work / "lanes"
    subprocess.run([compiler, "build", *args, "-o", binary], check=True)
    if subprocess.check_output([binary]) != expected:
        raise SystemExit("native arithmetic mismatch")
    image = bytearray(binary.read_bytes())
    startup, _ = guards(image, 3)
    # CPUID leaf zero reports no further leaves.
    image[startup.start() + 5:startup.start() + 7] = bytes.fromhex("31c0")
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
        byte_dots(options.compiler, directory)
