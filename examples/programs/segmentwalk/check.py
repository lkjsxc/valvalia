"""Compare one cumulative replay with checked-in traces and an independent model."""
import argparse
import difflib
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import delivery
import speed
import ownership
import threads

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
FIX = HERE / "fixtures"


def compare(name, expected, actual):
    if expected != actual:
        diff = difflib.unified_diff(expected.splitlines(True), actual.splitlines(True),
                                    fromfile="expected", tofile=name)
        raise SystemExit("".join(diff)[:2000])


def inspect(output):
    prefix = struct.pack("<BBIIHH", 1, 1, 2**32 - 2, 42, 256, 3)
    check = struct.pack("<H", sum(prefix + b"abc") % 65536)
    lines = output.splitlines()
    packet = bytes(map(int, lines[0].split("|")[0].split()))
    if packet != prefix + check + b"abc" or lines[1] != "x" * (8 * len(packet)):
        raise SystemExit("bad header or missed corruption")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 14), required=True)
    args = parser.parse_args()
    compiler = os.environ["VALVALIA_COMPILER"]
    inputs = sorted(FIX.glob("*.sw"))
    selected = [p for p in inputs if int(p.name[:2]) <= min(10, args.through)]
    for stage in range(1, min(10, args.through) + 1):
        count = sum(int(p.name[:2]) == stage for p in selected)
        required = {7: 2, 8: 2, 10: 6}.get(stage, 1)
        if count != required:
            raise SystemExit(f"stage {stage}: expected {required} fixtures, found {count}")
    script = "".join(p.read_text() for p in selected)
    expected = "".join(p.with_suffix(".txt").read_text() for p in selected)
    target = ROOT / "target"
    target.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target) as work:
        model = Path(work) / "model"
        subprocess.run(["rustc", "--edition=2021", "-O", HERE / "model.rs", "-o", model],
                       check=True, timeout=30)
        for name, cmd in [("Rust", [model]), (args.engine, [
                compiler, "run", HERE / "main.vva", "--engine", args.engine,
                "--grant", "input", "--grant", "out"])]:
            actual = subprocess.check_output(cmd, text=True, input=script, timeout=45)
            inspect(actual)
            delivery.verify(script, actual)
            delivery.arrivals(actual)
            compare(name, expected, actual)
            print(f"{name} through {min(10, args.through)} PASS {len(actual.splitlines())} lines", flush=True)
        if args.through >= 13:
            threads.check(HERE, Path(work), compiler, args.engine, actual, compare)
        if args.through >= 12:
            ownership.check(HERE, Path(work), compiler, args.engine)
        if args.through >= 11:
            speed.transfer(HERE, work, model, compiler, args.engine)
        print(f"{args.engine} through {args.through} PASS", flush=True)


if __name__ == "__main__":
    main()
