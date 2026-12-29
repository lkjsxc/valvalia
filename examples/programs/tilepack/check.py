"""Cumulative exact-output checks. All subprocesses have finite deadlines."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
COMPILER = Path(os.environ["VALVALIA_COMPILER"]).resolve()
FLAGS = ["--no-store", "--library-dir", COMPILER.parent / "library"]
GRANTS = ["--grant", "input", "--grant", "out"]


def cases(n):
    yield (HERE / "fixtures/grid.txt").read_text().strip(), "tiles 0011 3202 2233 1000"
    yield "grid 2 1 1 1 2 00 11 22 33", "tiles 0011 2233"
    yield "grid 8 1 1 1 1" + " 12301230"*8, "tiles " + "12301230"*8
    for body, error in [
        ("3", "side 1"), ("2 0", "range 2"), ("2 1 0", "range 3"),
        ("2 1 1 0", "range 4"), ("2 1 1 1 0", "range 5"),
        ("2 1 1 1 1 0", "width 6"), ("2 1 1 1 1 00", "end 7"),
        ("2 1 1 1 1 00 14", "pixel 7"), ("2 1 1 1 1 00 00 tail", "extra 8"),
        ("2 18446744073709551616", "overflow 2"), ("2 -1", "digit 2"),
        ("2 60 60 1 1", "cells 3"), ("8 32 32 1 2", "work 5"),
        ("2 32 1 64 256", "work 5"), ("2 64 1 1 256", "work 5"),
    ]:
        yield "grid " + body, "err " + error


def run(argv, data=b""):
    result = subprocess.run(argv, input=data, stdout=subprocess.PIPE, timeout=240)
    result.check_returncode()
    return result.stdout


def compare(label, cmd, records, tmp):
    assert records
    data = "".join(q+"\n" for q, _ in records).encode()
    expected = "".join(a+"\n" for _, a in records).encode()
    (tmp / "expected.txt").write_bytes(expected)
    got = run(cmd, data)
    count = got.count(b"\n")
    print(f"{label} expected={len(records)} completed={count} missing={max(0,len(records)-count)}")
    if got != expected:
        for i, (q, a) in enumerate(records):
            if got.splitlines()[i:i+1] != [a.encode()]:
                raise AssertionError((i, q[:200], a[:400], got.splitlines()[i:i+1][0][:400] if i<count else None))
        raise AssertionError("extra output or missing newline")
    print(f"{label} exact bytes OK")


def check(engine, n, tmp):
    records = list(cases(n))
    rust = tmp / "model"
    run(["rustc", "--edition=2021", "-O", HERE/"model.rs", "-o", rust])
    compare("Rust", [rust], records, tmp)
    cmd = [COMPILER, "run", HERE/"main.vva", *FLAGS, "--engine", engine, *GRANTS]
    compare(f"{engine} through={n}", cmd, records, tmp)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 2), required=True)
    args = parser.parse_args()
    target = HERE.parents[2] / "target"
    target.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target) as td:
        check(args.engine, args.through, Path(td))
