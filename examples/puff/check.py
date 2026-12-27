"""Compare both valvalia engines with zlib's puff and Python's gzip reader."""
import ctypes as c
import gzip
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zlib

SOURCE = Path(__file__).resolve().parent
ROOT = SOURCE.parents[1]
INPUTS = ROOT / "target" / "puff"
GRANTS = [flag for name in ("args", "input", "out", "errors", "status")
          for flag in ("--grant", name)]
ZLIB = {
    "puff.c": "4247d373526e74d9ec5ae7a81dee201133d0679f500db9726fe6e54963e7d5ae",
    "puff.h": "969b7be2a930db0cdcb19b0e5b29ae6741f5a8f663b6dba6d647e12ec60cfa8e",
    "Makefile": "d9d738030464aaae354196c14fd928adf591832fce7d71ac1977c1d8d4923a4b",
    "zeros.raw": "b7b0887089f7af1f6d1e0b4c0a1e8eddd10223b23554299455c6c9be71b653a3",
}
CORPUS = [
    "bench/compiler-call-data/gate/docs-at-start.patch.gz",
    "bench/compiler-call-data/landing/documentation.patch.gz",
    "bench/compiler-call-data/landing/production-source.patch.gz",
    "bench/compiler-call-data/landing/tests-and-gate.patch.gz",
    "bench/compiler-copy-sites-data/roles.samples.gz",
    "bench/unix-stream-data/wayland/launch-command.txt.gz",
    "tests/fixtures/real_programs_levenshtein.output.gz",
    "tools/fixtures/programs-package.tar.gz",
]
OVERLAP = bytes.fromhex("73 1c 05 00")


def reference(work):
    for name, digest in ZLIB.items():
        data = (INPUTS / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"wrong SHA-256 for {name}")
        (work / name).write_bytes(data)
    lib = work / "puff.so"
    subprocess.run(["cc", "-std=c99", "-O2", "-fPIC", "-shared", work / "puff.c",
                    "-o", lib], check=True)
    puff = c.CDLL(str(lib)).puff
    puff.argtypes = (c.c_void_p, c.POINTER(c.c_ulong), c.c_char_p, c.POINTER(c.c_ulong))
    puff.restype = c.c_int

    def inflate(raw, limit=None):
        buf = None if limit is None else c.create_string_buffer(limit)
        src, dst = c.c_ulong(len(raw)), c.c_ulong(limit or 0)
        code = puff(buf, c.byref(dst), raw, c.byref(src))
        data = buf.raw[:dst.value] if buf is not None and code == 0 else b""
        return code, src.value, dst.value, data

    return inflate


def corpus():
    records = [(path, (ROOT / path).read_bytes()) for path in CORPUS]
    digest = hashlib.sha256()
    for _, data in records:
        digest.update(hashlib.sha256(data).digest())
    if digest.hexdigest() != "afa53ea8120c0e479795f91dcabbe900611b1fd32b2cf91040dcc5efcbd9ecc2":
        raise ValueError("changed gzip corpus")
    return records


def output(code, data=b""):
    if code:
        return 1, b"", f"puff: {code}\n".encode()
    return 0, data, b""


def run(command, data, *args):
    result = subprocess.run([*command, *args], input=data, capture_output=True)
    return result.returncode, result.stdout, result.stderr


def compare(label, got, expected):
    if got != expected:
        status, data, error = got
        n = next((i for i, (a, b) in enumerate(zip(data, expected[1])) if a != b),
                 min(len(data), len(expected[1])))
        raise ValueError(f"{label}: exit {status}, {error[:160]!r}, {len(data)} bytes. "
                         f"Expected exit {expected[0]}, {expected[2]!r}, {len(expected[1])} bytes. "
                         f"Matching prefix {n} bytes")


def reject_mutant(compiler, work, expected):
    mutant = work / "mutant"
    mutant.mkdir()
    for name in ("main.vva", "program.vva", "cases.vva", "gzip.vva"):
        shutil.copyfile(SOURCE / name, mutant / name)
    source = (SOURCE / "puff.vva").read_text()
    guard = "distance > self.written"
    if source.count(guard) != 1:
        raise ValueError("distance guard changed")
    (mutant / "puff.vva").write_text(source.replace(guard, "distance >= self.written"))
    got = run([compiler, "run", mutant, "--"], OVERLAP, "raw")
    compare("mutant reached distance error", got, output(-11))
    try:
        compare("mutant", got, expected)
    except ValueError:
        return "rejected distance >= written (returned -11 for 259 A's)"
    raise ValueError("distance mutant escaped")


def raw_cases(work):
    lines = re.findall("@echo '([0-9a-f ]+)'", (work / "Makefile").read_text())
    if len(lines) != 19:
        raise ValueError("expected 19 puff coverage inputs")
    for i, line in enumerate(lines, 1):
        yield f"coverage {i}", bytes.fromhex(line)
    yield "reserved type", b"\x07"
    yield "overlap", OVERLAP
    yield "across blocks", bytes.fromhex("00 01 00 fe ff 41 1b 05 00")
    yield "trailing input", bytes.fromhex("03 00 ff")
    yield "zeros.raw", (work / "zeros.raw").read_bytes()


def check(compiler, work):
    inflate = reference(work)
    records = corpus()
    ir, exe = work / "main.vvair", work / "puff"
    subprocess.run([compiler, "ir", SOURCE, "-o", ir], check=True)
    subprocess.run([compiler, "build", ir, *GRANTS, "-o", exe], check=True)
    routes = {
        "native": [exe],
        "interpreter": [compiler, "run", ir, "--engine", "interpreter", *GRANTS, "--"],
    }

    code, used, size, data = inflate(OVERLAP, 259)
    if (code, used, size, data) != (0, 4, 259, b"A" * 259) or inflate(OVERLAP, 258)[0] != 1:
        raise ValueError("unexpected C overlap result")
    for engine, command in routes.items():
        compare(engine, run(command, OVERLAP, "raw", "258"), output(1))
        yield f"{engine} one byte short"
    yield reject_mutant(compiler, work, output(code, data))

    codes = {1}
    for name, raw in raw_cases(work):
        code, used, size, _ = inflate(raw)
        scan = int(code != 0), f"{code} {used} {size}\n".encode(), b""
        limit = size if code == 0 else 4096
        result, _, _, data = inflate(raw, limit)
        if result != code:
            raise ValueError(f"{name}: C scan and decode disagree")
        codes.add(code)
        for engine, command in routes.items():
            label = f"{engine} {name}"
            compare(label, run(command, raw, "scan"), scan)
            compare(label, run(command, raw, "raw", str(limit)), output(code, data))
            yield f"{label} scan and decode match C (code {code}, in {used}, out {size})"
    if codes != set(range(-11, 3)):
        raise ValueError(f"incomplete C status coverage: {sorted(codes)}")

    for path, member in records:
        # All eight files have the fixed ten-byte header and one trailer.
        expected = gzip.decompress(member)
        raw = member[10:-8]
        if member[3] != 0 or inflate(raw, len(expected)) != (0, len(raw), len(expected), expected):
            raise ValueError(f"{path}: C and gzip disagree")
        for engine, command in routes.items():
            compare(path, run(command, member, "gzip"), output(0, expected))
            yield f"{engine} {path} matches C and gzip ({len(expected)} bytes)"

    member = records[-1][1]
    head = member[:3] + b"\x1e" + member[4:10] + b"\x02\0abname\0comment\0"
    extra = head + (zlib.crc32(head) & 65535).to_bytes(2, "little") + member[10:]
    damaged = member[:10] + b"\x07" + member[11:]
    short = member[:-9] + member[-8:]
    if inflate(damaged[10:-8])[0] != -1 or inflate(short[10:-8])[0] != 2:
        raise ValueError("unexpected C errors for damaged corpus member")
    for name, source, wanted in [
        ("optional fields", extra, output(0, gzip.decompress(extra))),
        ("header CRC", extra[:9] + b"!" + extra[10:], output(-12)),
        ("trailer CRC", member[:-8] + bytes([member[-8] ^ 1]) + member[-7:], output(-12)),
        ("reserved type", damaged, output(-1)),
        ("short payload", short, output(2)),
    ]:
        for engine, command in routes.items():
            compare(name, run(command, source, "gzip"), wanted)
            yield f"{engine} gzip {name}"


if __name__ == "__main__":
    compiler = Path(sys.argv[1] if len(sys.argv) > 1 else "target/valvalia").resolve()
    passed, expected = 0, 1 + 2 * (1 + 24 + 8 + 5)
    try:
        with tempfile.TemporaryDirectory(dir=INPUTS) as directory:
            for result in check(compiler, Path(directory)):
                print(result, flush=True)
                passed += 1
        if passed != expected:
            raise ValueError("incomplete result set")
    except Exception as error:
        print(f"puff failed after {passed}/{expected} checks: {error}", file=sys.stderr)
        raise
    print(f"puff complete: {passed}/{expected} checks")
