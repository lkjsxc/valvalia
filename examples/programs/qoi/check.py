"""Compare the prebuilt C, native and interpreted QOI programs on identical streams."""
import argparse
from hashlib import sha256
from itertools import chain
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from PIL import Image

from inputs import pinned
from vectors import END, OFFICIAL, SEED, damaged, generated, header, pictures

SOURCE = Path(__file__).resolve().parent
GRANTS = [flag for name in ("args", "input", "out", "errors", "status")
          for flag in ("--grant", name)]
# Encode and decode 27 images, re-decode two alternate encodings,
# request four channel conversions and reject seven malformed headers and a bad output request.
REQUESTS = 27 * 2 + 2 + 4 + 7 + 1


def routes(work):
    compiler = Path(os.environ.get("VALVALIA_COMPILER", "target/valvalia")).resolve()
    flags = ["--no-store"]
    if "VALVALIA_LIBRARY_DIR" in os.environ:
        flags += ["--library-dir", Path(os.environ["VALVALIA_LIBRARY_DIR"]).resolve()]
    print("host", platform.node(), "compiler", sha256(compiler.read_bytes()).hexdigest())
    for name in ("reference", "native", "qoi.vvair"):
        print(name, sha256((work / name).read_bytes()).hexdigest())
    return {
        "C": [work / "reference"],
        "native": [work / "native"],
        "interpreter": [compiler, "run", work / "qoi.vvair", "--engine", "interpreter",
                        *flags, *GRANTS, "--"],
    }, [compiler, "run", *flags]


def observe(command, args, data, invalid=False):
    with TemporaryDirectory() as cwd:
        start = perf_counter_ns()
        result = subprocess.run([*command, *args], input=data, cwd=cwd,
                                capture_output=True, timeout=1800)
        elapsed = perf_counter_ns() - start
        if os.listdir(cwd):
            raise ValueError(f"{command} {args} wrote files in its working directory")
    status, error = (1, b"qoi: invalid input\n") if invalid else (0, b"")
    if (result.returncode, result.stderr) != (status, error):
        raise ValueError(f"{command} {args} exit {result.returncode}, stderr {result.stderr[:512]!r}")
    return result.stdout, elapsed


def compare(label, actual, expected):
    if actual != expected:
        offset = next((i for i, (a, b) in enumerate(zip(actual, expected)) if a != b),
                      min(len(actual), len(expected)))
        raise ValueError(f"{label}: mismatch at {offset}, got {actual[offset:offset+8].hex()}, "
                         f"expected {expected[offset:offset+8].hex()}")


def requests(work, reference):
    pinned(work, "qoi.h")
    for name, shape, raw, original in chain(pictures(work), generated()):
        encode = ["encode", *map(str, shape)]
        encoded, _ = observe(reference, encode, raw)
        compare(name + " C header", encoded[:14], header(shape))
        compare(name + " C end", encoded[-8:], END)
        if name == "slots":
            compare(name + " C full table", encoded[-72:-8], bytes(range(64)))
        if name in ("run-62", "run-63"):
            compare(name + " C run", encoded[14:-8], b"\xfd" if name == "run-62" else b"\xfd\xc0")
        yield name + "/encode", encode, raw, encoded, False

        source = encoded if original is None else original
        decoded, _ = observe(reference, ["decode"], source)
        compare(name + " C pixels", decoded, raw)
        yield name + "/decode", ["decode"], source, decoded, False
        if name in ("edgecase", "all-tags"):
            if name == "edgecase":
                compare("edgecase archive prefix", source[:99], encoded[:99])
                compare("edgecase byte 99", source[99:100] + encoded[99:100], b"\x35\x7b")
            decoded, _ = observe(reference, ["decode"], encoded)
            compare(name + " C re-encoding", decoded, raw)
            yield name + "/canonical", ["decode"], encoded, decoded, False
        elif name in OFFICIAL:
            compare(name + " archive", encoded, source)

        if name in ("alpha", "noise-3", "noise-4", "all-tags"):
            channels = 7 - shape[2]
            args = ["decode", str(channels)]
            converted, _ = observe(reference, args, source)
            old, new = ("RGB", "RGBA") if channels == 4 else ("RGBA", "RGB")
            compare(name + " C conversion", converted,
                    Image.frombytes(old, shape[:2], raw).convert(new).tobytes())
            yield name + "/convert", args, source, converted, False

        if name == "run-1":
            args = ["decode", "2"]
            answer, _ = observe(reference, args, encoded, invalid=True)
            compare("C channel request", answer, b"")
            yield "channels/request", args, encoded, answer, True

    for name, data in damaged():
        answer, _ = observe(reference, ["decode"], data, invalid=True)
        compare(name + " C rejection", answer, b"")
        yield name + "/invalid", ["decode"], data, answer, True


def wrong_encoder(work, run, engine, args, raw, expected):
    with TemporaryDirectory(dir=work) as tmp:
        mutant = Path(tmp)
        for name in ("main.vva", "program.vva", "cases.vva"):
            shutil.copyfile(SOURCE / name, mutant / name)
        source = (SOURCE / "codec.vva").read_text()
        if source.count("run == 62") != 1:
            raise ValueError("run guard changed")
        (mutant / "codec.vva").write_text(source.replace("run == 62", "run == 63"))
        wrong, _ = observe([*run, mutant, "--engine", engine, "--"], args, raw)
        compare("mutant reached wrong tag", wrong, expected[:14] + b"\xfe" + expected[-8:])
        try:
            compare(engine + " mutant", wrong, expected)
        except ValueError as error:
            print("rejected", error)
            return
        raise ValueError("run mutant escaped")


def check(work):
    commands, run = routes(work)
    print("generated seed", SEED)
    engines = ("native", "interpreter")
    split = None
    seen = set()
    for label, args, data, expected, invalid in requests(work, commands["C"]):
        if label in seen:
            raise ValueError(f"duplicate request {label}")
        seen.add(label)
        if label == "run-63/encode":
            split = args, data, expected
        for engine in engines:
            actual, _ = observe(commands[engine], args, data, invalid)
            compare(label + " " + engine, actual, expected)
            yield f"{label} {engine} in={sha256(data).hexdigest()} out={sha256(actual).hexdigest()}"
    if len(seen) != REQUESTS or split is None:
        raise ValueError(f"expected {REQUESTS} requests including the 63-pixel run, got {len(seen)}")
    for engine in engines:
        wrong_encoder(work, run, engine, *split)
        yield f"{engine} caught 63-pixel mutant"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    work = parser.parse_args().work.resolve()
    expected = (REQUESTS + 1) * 2
    passed = 0
    try:
        for result in check(work):
            print(result, flush=True)
            passed += 1
        if passed != expected:
            raise ValueError("incomplete result set")
    except Exception as error:
        print(f"QOI failed after {passed}/{expected} checks: {error}", file=sys.stderr)
        raise
    print(f"QOI complete: {passed}/{expected} checks")
