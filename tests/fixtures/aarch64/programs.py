"""Exercise standalone consumers on one checked program per example."""
from dataclasses import dataclass
import gzip
from pathlib import Path
import subprocess
import sys
import zlib


@dataclass(frozen=True)
class Case:
    data: bytes = b""
    arguments: tuple[str, ...] = ()
    status: int = 0
    output: bytes | None = None
    error: bytes | None = b""


def workloads():
    command = "args input out errors status"
    black = bytes(3)
    qoi = b"qoif" + (1).to_bytes(4, "big") * 2 + b"\x03\x00\xc0" + bytes(7) + b"\x01"
    yield "qoi", command, [
        Case(black, ("encode", "1", "1", "3", "0"), output=qoi),
        Case(qoi, ("decode",), output=black),
        Case(b"qoif", ("decode",), 1, b"", b"qoi: invalid input\n"),
    ]
    body = bytes(range(256)) * 3
    stream = zlib.compressobj(wbits=-15)
    raw = stream.compress(body) + stream.flush()
    yield "puff", command, [
        Case(raw, ("raw",), output=body),
        Case(gzip.compress(body, mtime=0), ("gzip",), output=body),
        Case(raw[:2], ("raw",), 1, b"", None),
    ]
    # The published 'abc' vector in examples/blake3/README.md.
    yield "blake3", "input out errors status", [
        Case(b"abc", output=b"6437b3ac38465133ffb63b75273a8db548c558465d79db03fd359c6cd5bd9d85\n"),
        Case(bytes(range(251)) * 17),
    ]
    yield "avt", "input out", [Case(b"\x1b[31\xfem!")]
    yield "avt/screen", "input out", [Case(b"abcdefghij\xff6x3\xfc\x1b[31m!")]
    yield "qr", "input out status", [Case(b"\x00\xffhello")]
    yield "document_tree", "output", [Case()]
    yield "object_graph", "arguments output", [Case(arguments=("37", "9", "11"))]
    yield "micrograd", "out", [Case()]
    yield "clox", command + " clock", [
        Case(b"print 6 * 7;\n", output=b"42\n"),
        Case(b"fun make(x) { fun get() { return x; } return get; } print make(11)();\n",
             ("--stress-gc",), output=b"11\n"),
        Case(b"invalid\n", ("--unknown",), 64, b"",
             b"usage: clox [--batch] [--stress-gc] < script.lox\n"),
    ]


def observe(name, route, command, case):
    result = subprocess.run([*command, *case.arguments], input=case.data, capture_output=True, timeout=240)
    actual = result.returncode, result.stdout, result.stderr
    expected = case.status, case.output, case.error
    if any(goal is not None and seen != goal for seen, goal in zip(actual, expected)):
        raise ValueError((name, route, case.arguments, result.returncode, result.stdout[:256], result.stderr[:512]))
    if (case.output is None and not result.stdout) or (case.error is None and not result.stderr):
        raise ValueError((name, route, "missing output", case.arguments))
    return actual


def compare(compiler, emulator, work, name, grants, cases):
    script = name if "/" in name else name + "/main"
    source = Path("examples") / f"{script}.vva"
    ir = work / "program.vvair"
    subprocess.run([compiler, "ir", source, "--no-store", "-o", ir], check=True, timeout=240)
    flags = [ir, "--no-store"]
    for grant in grants.split():
        flags.extend(["--grant", grant])
    interpreter = [compiler, "run", *flags, "--engine", "interpreter", "--"]
    baseline = [observe(name, "interpreter", interpreter, case) for case in cases]
    for arch in ("x86_64", "aarch64"):
        image = work / arch
        subprocess.run([compiler, "build", *flags, "--target", arch + "-linux", "-o", image],
                       check=True, timeout=240)
        command = [emulator, image] if arch == "aarch64" else [image]
        for case, expected in zip(cases, baseline):
            actual = observe(name, arch, command, case)
            if expected != actual:
                raise ValueError((name, arch, case.arguments, "different bytes or status"))
    print(f"ok {name} ({len(cases)} inputs) interpreter, x86-64 and AArch64", flush=True)


if __name__ == "__main__":
    compiler, emulator, folder = (Path(arg).resolve() for arg in sys.argv[1:])
    for workload in workloads():
        compare(compiler, emulator, folder, *workload)
