"""Build an input batch, then compare each reply with both independent answers."""
import argparse
import os
from pathlib import Path
from struct import pack
import subprocess

HERE = Path(__file__).resolve().parent
WORK = Path("target/linkfold")
WORK.mkdir(parents=True, exist_ok=True)
COMPILER = os.environ["VALVALIA_COMPILER"]


def frame(b):
    return pack("<I", len(b)) + b


def name(s):
    return bytes([len(s)]) + s.encode("ascii")


def obj(sec=(), sym=(), rel=()):
    buf = pack("<2sBHH", b"L\x01", len(sec), len(sym), len(rel))
    for label, power, data in sec:
        buf += name(label) + pack("<BH", power, len(data)) + data
    for label, binding, section, value in sym:
        buf += name(label) + pack("<BBH", binding, section, value)
    for row in rel:
        buf += pack("<BHBHh", *row)
    return buf


def cases(stage):
    sample = obj([("t", 2, b"\x00\xff")], [("x", 3, 0, 1)], [(0, 0, 1, 0, -9)])
    yield b"\1" + sample, "L 1 1 1 1\nS t 4 [0, 255]\nY x 3 0 1\nR 0 0 1 0 -9\n"
    ends = [0, 1, 2, 3, 5, 7, 8, 9, 10, 12, 14, 15, 16, 17, 18, 20, 21, 23, 24, 26]
    for n in range(len(sample)):
        at = max(x for x in ends if x <= n)
        yield b"\1" + sample[:n], f"error short {at}\n"
    for i, kind, at in [(0, "magic", 0), (1, "version", 1), (8, "name", 7),
                        (9, "align", 9), (16, "bind", 16), (17, "definition", 17),
                        (21, "place", 20), (23, "kind", 23), (24, "symbol", 24)]:
        yield b"\1" + sample[:i] + b"\xff" + sample[i+1:], f"error {kind} {at}\n"
    yield b"\1" + sample + b"\0", "error extra 28\n"
    yield b"\1" + obj([], [("y", 0, 1, 0)]), "error reserved 10\n"


def run(argv, data):
    return subprocess.run(argv, input=data, stdout=subprocess.PIPE,
                          timeout=45, check=True).stdout


def check(engine, stage):
    examples = list(cases(stage))
    data = b"".join(frame(b) for b, _ in examples)
    expected = "".join(s + ".\n" for _, s in examples).encode()
    (WORK / "requests").write_bytes(data)
    (WORK / "expected").write_bytes(expected)
    model = WORK / "model"
    run(["rustc", "--edition=2021", HERE / "model.rs", "-o", model], b"")
    command = [COMPILER, "run", HERE / "main.vva", "--engine", engine,
               "--grant", "input", "--grant", "out"]
    for label, argv in [("Rust", [model]), (engine, command)]:
        got = run(argv, data)
        (WORK / label).write_bytes(got)
        if got != expected:
            a, b = got.split(b".\n"), expected.split(b".\n")
            i = next(j for j in range(max(len(a), len(b))) if a[j:j+1] != b[j:j+1])
            raise SystemExit(f"{label} case {i} got {a[i:i+1]!r} expected {b[i:i+1]!r}")
    print(f"PASS {engine} through {stage}, {len(examples)} replies match Rust and Python")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=("interpreter", "native"))
    parser.add_argument("--through", type=int, required=True)
    args = parser.parse_args()
    check(args.engine, args.through)
