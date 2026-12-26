"""Compare the checked QOI program with pinned qoi.h and all eight PNG/QOI pairs."""
import ctypes as c
import hashlib
import io
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
from zipfile import ZipFile

from PIL import Image

SOURCE = Path(__file__).resolve().parent
INPUTS = SOURCE.parents[1] / "target" / "qoi"
PAIR_COUNT = 8
GRANTS = [flag for name in ("args", "input", "out", "errors", "status")
          for flag in ("--grant", name)]


def pinned(name, sha256):
    data = (INPUTS / name).read_bytes()
    if hashlib.sha256(data).hexdigest() != sha256:
        raise ValueError(f"wrong SHA-256 for {name}")
    return data


class Desc(c.Structure):
    _fields_ = [("width", c.c_uint), ("height", c.c_uint),
                ("channels", c.c_ubyte), ("colorspace", c.c_ubyte)]


def reference(work):
    header = pinned("qoi.h", "7de6fca1a285b1c20d38f2723dec8b774eb9f144edb9710800a95feeea09375a")
    lib = work / "qoi.so"
    subprocess.run(["cc", "-std=c99", "-O2", "-fPIC", "-shared", "-DQOI_IMPLEMENTATION",
                    "-DQOI_NO_STDIO", "-x", "c", "-", "-o", lib], input=header, check=True)
    qoi = c.CDLL(str(lib))
    qoi.qoi_encode.argtypes = (c.c_char_p, c.POINTER(Desc), c.POINTER(c.c_int))
    qoi.qoi_encode.restype = c.c_void_p
    qoi.qoi_decode.argtypes = (c.c_char_p, c.c_int, c.POINTER(Desc), c.c_int)
    qoi.qoi_decode.restype = c.c_void_p
    qoi.free.argtypes = (c.c_void_p,)
    qoi.free.restype = None
    return qoi


def encode(qoi, shape, pixels):
    width, height, channels, _ = shape
    if len(pixels) != width * height * channels:
        raise ValueError("pixel count disagrees with descriptor")
    length = c.c_int()
    ptr = qoi.qoi_encode(pixels, Desc(*shape), c.byref(length))
    if not ptr:
        raise ValueError("C encoder refused image")
    try:
        return c.string_at(ptr, length.value)
    finally:
        qoi.free(ptr)


def pictures(qoi):
    archive = pinned("qoi_test_images.zip", "bd557fb208222478d9eefcae59fb473d10e047fd7a8885fcff48861f86599165")
    with ZipFile(io.BytesIO(archive)) as files:
        pngs = {name[:-4] for name in files.namelist() if name.endswith(".png")}
        qois = {name[:-4] for name in files.namelist() if name.endswith(".qoi")}
        if pngs != qois or len(pngs) != PAIR_COUNT:
            raise ValueError("expected eight PNG/QOI pairs")
        for base in sorted(pngs):
            name = Path(base).name
            original = files.read(base + ".qoi")
            shape = struct.unpack(">IIBB", original[4:14])
            with Image.open(io.BytesIO(files.read(base + ".png"))) as png:
                if png.size != shape[:2] or shape[2] not in (3, 4):
                    raise ValueError(f"{name}: unexpected dimensions or channels")
                pixels = png.convert("RGBA" if shape[2] == 4 else "RGB").tobytes()
            yield name, shape, pixels, encode(qoi, shape, pixels), original


def compare(label, actual, expected):
    if actual != expected:
        offset = next((i for i, (a, b) in enumerate(zip(actual, expected)) if a != b),
                      min(len(actual), len(expected)))
        raise ValueError(f"{label}: mismatch at {offset}, got {actual[offset:offset+8].hex()}, "
                         f"expected {expected[offset:offset+8].hex()}")


def check(compiler, work):
    qoi = reference(work)
    ir = work / "main.vvair"
    exe = work / "qoi"
    subprocess.run([compiler, "ir", SOURCE, "-o", ir], check=True)
    subprocess.run([compiler, "build", ir, *GRANTS, "-o", exe], check=True)
    routes = {
        "native": [exe],
        "interpreter": [compiler, "run", ir, "--engine", "interpreter", *GRANTS, "--"],
    }

    for n in (62, 63):
        shape = (n, 1, 3, 0)
        pixels = bytes(3 * n)
        expected = encode(qoi, shape, pixels)
        compare(f"C run {n}", expected[14:-8], b"\xfd" if n == 62 else b"\xfd\xc0")
        for engine, cmd in routes.items():
            actual = subprocess.check_output([*cmd, "encode", *map(str, shape)], input=pixels)
            compare(f"{engine} run {n}", actual, expected)
        yield f"run {n} on both engines: {expected[14:-8].hex()}"

    # Use the 63-pixel image for both negative controls.
    shape = (63, 1, 3, 0)
    pixels = bytes(63 * 3)
    expected = encode(qoi, shape, pixels)
    damaged = b"!" + expected[1:]
    if qoi.qoi_decode(damaged, len(damaged), Desc(), 0):
        raise ValueError("C accepted bad magic")
    for engine, cmd in routes.items():
        result = subprocess.run([*cmd, "decode"], input=damaged, capture_output=True)
        if (result.returncode, result.stdout, result.stderr) != (1, b"", b"qoi: invalid input\n"):
            raise ValueError(f"{engine}: expected bad magic rejection, got {result}")
    yield "C and both engines refused bad magic"

    mutant = work / "mutant"
    mutant.mkdir()
    for name in ("main.vva", "program.vva", "cases.vva"):
        shutil.copyfile(SOURCE / name, mutant / name)
    source = (SOURCE / "codec.vva").read_text()
    if source.count("run == 62") != 1:
        raise ValueError("run guard changed")
    (mutant / "codec.vva").write_text(source.replace("run == 62", "run == 63"))
    wrong = subprocess.check_output([compiler, "run", mutant, "--", "encode", *map(str, shape)], input=pixels)
    compare("mutant reached wrong tag", wrong, expected[:14] + b"\xfe" + expected[-8:])
    try:
        compare("mutant run 63", wrong, expected)
    except ValueError as error:
        yield f"rejected {error}"
    else:
        raise ValueError("run mutant escaped")

    for name, shape, pixels, encoded, original in pictures(qoi):
        for engine, cmd in routes.items():
            got = subprocess.check_output([*cmd, "encode", *map(str, shape)], input=pixels)
            compare(f"{name} {engine} encode", got, encoded)
            yield f"{name} {engine} encode matches C ({len(got)} bytes)"
            got = subprocess.check_output([*cmd, "decode"], input=original)
            compare(f"{name} {engine} decode", got, pixels)
            yield f"{name} {engine} decode matches PNG ({len(got)} bytes)"


if __name__ == "__main__":
    compiler = Path(sys.argv[1] if len(sys.argv) > 1 else "target/valvalia").resolve()
    expected = 4 + PAIR_COUNT * 4
    passed = 0
    try:
        with tempfile.TemporaryDirectory(dir=INPUTS) as directory:
            for result in check(compiler, Path(directory)):
                print(result, flush=True)
                passed += 1
        if passed != expected:
            raise ValueError("incomplete result set")
    except Exception as error:
        print(f"QOI failed after {passed}/{expected} checks: {error}", file=sys.stderr)
        raise
    print(f"QOI complete: {passed}/{expected} checks")
