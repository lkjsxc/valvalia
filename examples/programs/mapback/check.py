"""Cumulative Map Back checks. Run from the repository root."""
import argparse
from dataclasses import dataclass
import difflib
import os
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
WORK = Path("target/mapback")


def pack(*values):
    def token(v):
        if isinstance(v, int):
            return f"{v},"
        if isinstance(v, (list, tuple)):
            return pack(len(v), *v)
        return f"{len(v.encode())}:{v}"
    return "".join(map(token, values))


def bundle(mapping, lengths=(4,), sources=("a.ts",), names=("add",), path="a.js"):
    return pack(path, sources, names, lengths, mapping)


def frames(*rows):
    return pack(len(rows)) + "".join(pack(*row) for row in rows)


@dataclass
class Case:
    line: str
    answer: str
    rust: bool = True


def vlq(n):
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
    value = 2 * abs(n) + int(n < 0)
    out = ""
    while value >= 32:
        out += alphabet[32 + value % 32]
        value //= 32
    return out + alphabet[value]


def encode(lines):
    previous = [0] * 5
    text = ""
    absolute = []
    for i, markers in enumerate(lines):
        if i:
            text += ";"
        previous[0] = 0
        for j, marker in enumerate(markers):
            if j:
                text += ","
            absolute.append(" ".join(map(str, (len(text), i, *marker))))
            for k, value in enumerate(marker):
                text += vlq(value - previous[k])
                previous[k] = value
    return text, "\n".join([f"absolute {len(absolute)}", *absolute])


def cases(stage):
    sample = (HERE / "sample.in").read_text().rstrip("\n")
    yield Case(sample, "build v1 a.js 1 1 1 6 2\nframe a.js 0 1\nframe a.js 0 3")
    yield Case("I" + pack("日") + bundle("", (0,), (), (), "π") + pack(0),
               "build 日 π 0 0 1 0 0")
    for line, expected in [
        ("", "command 0"), ("?", "command 0"), ("I0:", "empty 1"),
        ("I1", "short 2"), ("I4:xy", "short 3"), ("I-1", "decimal 1"),
        ("I1:é", "utf8 3"), ("I129:", "limit 3"),
        ("I1:v1:x257,", "limit 9"), ("I1:v1:x0,0,0,", "no-lines 11"),
        ("I1:v1:x0,0,1,1000001,", "limit 19"),
        (sample + "!", f"trailing {len(sample)}"),
        ("I1:v" + bundle("") + "1025,", f"limit {7 + len(bundle(''))}"),
    ]:
        yield Case(line, "error " + expected)

    if stage >= 2:
        for value in [0, 1, -1, 15, -15, 16, -16, 31, -31, 511, -512, 32768, -999999, 1000000]:
            code = vlq(value)
            for cut in range(len(code) + 1):
                yield Case("N" + pack(code, cut), f"number {value}")
        for code, reason in [("B", "negative-zero 0"), ("gA", "long 1"),
                             ("hA", "long 1"), ("", "unfinished 0"), ("+", "unfinished 1"),
                             ("ggggg", "range 4"), ("AA", "extra 1"), ("!", "digit 0"),
                             (vlq(-1000001), "range 4")]:
            for cut in range(len(code) + 1):
                yield Case("N" + pack(code, cut), "error " + reason)

    if stage >= 3:
        for text, count, answer in [
            ("", 1, "segments 0"), (";;", 3, "segments 0"),
            ("A;;CAAD,EAACA;", 4, "segments 3\n0 0 0\n2 3 1 0 0 -1\n2 8 2 0 0 1 0"),
            (",", 1, "error empty-segment 0"), ("A,", 1, "error empty-segment 2"),
            ("A,,A", 1, "error empty-segment 2"), ("A,;", 2, "error empty-segment 2"),
            (";,A", 2, "error empty-segment 1"), ("AA", 1, "error arity 0"),
            ("AAA", 1, "error arity 0"), ("AAAAAA", 1, "error arity 0"),
            ("g;", 2, "error unfinished 1"), (";", 1, "error lines 0"),
            ("A", 2, "error lines 1"), ("A," * 8192 + "A", 1, "error segments 16384"),
        ]:
            yield Case("S" + bundle(text, [4] * count), answer)

    if stage >= 4:
        for text, why in [("D", "position 0"), ("ADAA", "position 0"),
                          ("AADA", "position 0"), ("AAAD", "position 0"),
                          ("AAAAD", "position 0"), ("ACAA", "source 0"),
                          ("AAAAC", "name 0"), ("I", "column 0"),
                          ("A,A", "order 2"), ("C,D", "order 2")]:
            yield Case("D" + bundle(text), "error " + why)
        huge = "AA" + vlq(1000000) + "A"
        yield Case("D" + bundle(huge + ",CACA"), "error position 9")
        yield Case("D" + bundle("A", [0]), "error column 0")
        rows = [[(1, 1, 57, 1024, 1), (2,), (3, 1, 56, 2)], [], [],
                [(0, 0, 4, 1, 0), (1, 0, 0, 99, 1)]]
        text, desc = encode(rows)
        yield Case("D" + bundle(text, (4, 0, 0, 2), ("a", "b"), ("x", "y")), desc)


def compare(cmd, tests, timeout=50):
    batch = "".join(t.line + "\n" for t in tests).encode()
    expected = "".join(t.answer + "\n.\n" for t in tests)
    result = subprocess.run(cmd, input=batch, stdout=subprocess.PIPE, timeout=timeout, check=True)
    actual = result.stdout.decode()
    if expected != actual:
        diff = difflib.unified_diff(expected.splitlines(), actual.splitlines(), n=2)
        raise SystemExit("\n".join(list(diff)[:40]))


def rust():
    path = WORK / "witness"
    subprocess.run(["rustc", "--edition=2021", "-O", HERE / "witness.rs", "-o", path],
                   check=True, timeout=30)
    return [path]


def program(engine, main=HERE / "main.vva"):
    compiler = Path(os.environ["VALVALIA_COMPILER"])
    return [compiler, "run", main, "--no-store", "--library-dir", compiler.parent / "library",
            "--engine", engine, "--grant", "input", "--grant", "out"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=("interpreter", "native"))
    parser.add_argument("--through", type=int, required=True, choices=range(1, 5))
    args = parser.parse_args()
    WORK.mkdir(exist_ok=True, parents=True)
    tests = list(cases(args.through))
    shared = [t for t in tests if t.rust]
    compare(rust(), shared)
    compare(program(args.engine), tests)
    print(f"PASS through {args.through} {args.engine} {len(tests)} cases, Rust {len(shared)}")


if __name__ == "__main__":
    main()
