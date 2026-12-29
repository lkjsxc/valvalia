"""Run from the repository root with VALVALIA_COMPILER set."""
import argparse
import os
from pathlib import Path
import subprocess

from oracle import Trace

ROOT = Path(__file__).resolve().parent
WORK = ROOT.parents[2] / "target" / "linebounce"
V = Path(os.environ["VALVALIA_COMPILER"]).resolve()
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]
GRANTS = ["--grant", "input", "--grant", "out"]


def run(cmd, data=b""):
    p = subprocess.run(cmd, input=data, capture_output=True, timeout=45)
    if p.returncode or p.stderr:
        raise RuntimeError(f"{cmd} exited {p.returncode}\n{p.stderr.decode()[:2000]}")
    return p.stdout


def suite(stage):
    fixtures = ROOT / "fixtures"
    data = (fixtures / "basic.in").read_text()
    expected = (fixtures / "basic.out").read_text()
    number = data.count("\n")
    more = [
        ("", 1, "width"), ("1", 2, "cores"), ("1 0", 3, "cores"),
        ("1 9 x=1 |", 3, "cores"), ("1 1 |", 5, "fields"),
        ("1 1 x=0", 8, "separator"), ("1 1 x |", 5, "field"),
        ("1 1 X=2 |", 5, "name"), ("1 1 x=1000001 |", 5, "offset"),
        ("1  1  x=+1 |", 7, "offset"), ("1 1 x=0 | Rx", 11, "core"),
        ("1 1 x=0 |" + " 0Rx" * 1025, 4107, "events"),
    ]
    for line, column, error in more:
        number += 1
        data += line + "\n"
        expected += f"error {number} {column} {error}\n"
    for t in cases(stage):
        number += 1
        data += t.source() + "\n"
        expected += t.answer(number)
    return number, data.encode(), expected.encode()


def cases(stage):
    yield Trace(((7, "R", 1),), 1_000_000, 8, (999999, 1000000))
    if stage >= 2:
        yield Trace(((0, "R", 0), (0, "R", 1), (1, "R", 1)))
        yield Trace(((1, "W", 0), (0, "R", 1), (1, "R", 1), (0, "R", 0)))
    if stage >= 3:
        yield Trace(((0,"W",0), (1,"W",1), (1,"W",0), (0,"R",1), (2,"R",0),
                     (1,"W",0), (0,"R",0)), cores=3)


def compare(tag, got, expected):
    if got != expected:
        for n, (x, y) in enumerate(zip(got.splitlines(True), expected.splitlines(True)), 1):
            if x != y:
                raise AssertionError(f"{tag} line {n} got {x!r}, expected {y!r}")
        raise AssertionError(f"{tag} size {len(got)}, expected {len(expected)}")


def check(engine, stage):
    WORK.mkdir(parents=True, exist_ok=True)
    count, data, expected = suite(stage)
    (WORK / "cases.in").write_bytes(data)
    (WORK / "cases.out").write_bytes(expected)
    rust = WORK / "reference"
    run(["rustc", "--edition=2021", ROOT / "reference.rs", "-o", rust])
    compare("rust", run([rust], data), expected)
    command = [V, "run", ROOT / "main.vva", *FLAGS, "--engine", engine, *GRANTS]
    compare(engine, run(command, data), expected)
    print(f"complete through {stage} {engine} + Rust {count}/{count} traces {len(expected)} bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 4), required=True)
    args = parser.parse_args()
    check(args.engine, args.through)
