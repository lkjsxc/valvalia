"""Check complete scripts against expected output on one engine and in Rust."""
import oracle
import argparse
import difflib
import os
import re
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
V = Path(os.environ["VALVALIA_COMPILER"]).resolve()
OPTIONS = ["--no-store", "--library-dir", V.parent / "library"]
GRANTS = ["--grant", "input", "--grant", "out"]


def run(command, data=b""):
    result = subprocess.run(command, input=data, capture_output=True, timeout=45)
    if result.returncode:
        raise RuntimeError(f"{command}: {result.returncode}\n{result.stderr.decode(errors='replace')}")
    return result.stdout


def compare(name, expected, got):
    if got != expected:
        diff = difflib.unified_diff(expected.decode().splitlines(True),
                                    got.decode().splitlines(True), "expected", name)
        raise AssertionError("".join(diff)[:1600] or repr(got[:160]))


def cases(stage):
    for path in sorted((HERE / "fixtures").glob("*.in")):
        if int(path.name[:2]) <= stage:
            yield path.stem, path.read_bytes(), path.with_suffix(".out").read_bytes()


    if stage >= 3:
        script = b"video 1 1 24 2\n00\n10\n20\nsave 4 2\nsave 5 1\nend\n"
        yield "sample", script, oracle.simulate(script)


    if stage >= 4:
        script = b"video 1 1 12 1\n01\nsave 7 1 3\n02\nsave 8 1 2\n03\n04\nsave 9 1 2\nend\n"
        yield "future", script, oracle.simulate(script)


    if stage >= 5:
        script = b"video 1 1 25 1\n00\nsave 10 1 3\nsave 11 1 2\n01\nheld\n02\nheld\n03\nheld\nend\n"
        yield "retain", script, oracle.simulate(script)


    if stage >= 6:
        script = b"video 2 1 15 4\ntrace\n0102\n0102\n0103\n0201\nsave 1 4\nend\n"
        yield "adjacent", script, oracle.simulate(script)


def check(engine, stage, work):
    batch = list(cases(stage))
    data = b"".join(script for _, script, _ in batch)
    pieces = []
    offset = 0
    for _, script, output in batch:
        def renumber(match):
            return b"error %d " % (int(match[1]) + offset)
        pieces.append(re.sub(rb"(?m)^error ([1-9][0-9]*) ", renumber, output))
        offset += script.count(b"\n")
    expected = b"".join(pieces)
    assert batch and len(data) <= 131072
    rust = work / "rust"
    run(["rustc", "--edition=2021", "-O", HERE / "witness.rs", "-o", rust])
    compare("rust", expected, run([rust], data))
    command = [V, "run", HERE / "main.vva", *OPTIONS, "--engine", engine, *GRANTS]
    got = run(command, data)
    compare(engine, expected, got)
    if stage >= 3:
        assert oracle.unpack(got, work) >= 5
    print(f"PASS {engine} through {stage} + Rust, {len(batch)}/{len(batch)} scripts, "
          f"{len(got.splitlines())} lines complete")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 7), required=True)
    args = parser.parse_args()
    (ROOT / "target").mkdir(exist_ok=True)
    with TemporaryDirectory(dir=ROOT / "target") as directory:
        check(args.engine, args.through, Path(directory))
