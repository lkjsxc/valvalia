"""Compare whole text responses, including errors. Run from the repository root."""

import argparse
import difflib
import os
from pathlib import Path
import subprocess
import oracle
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
FIX = HERE / "fixtures"
V = Path(os.environ["VALVALIA_COMPILER"]).resolve()
OPTIONS = ["--no-store", "--library-dir", V.parent / "library"]
GRANTS = ["--grant", "input", "--grant", "out"]


def cases(stage):
    yield (FIX / "read.trace").read_text(), (FIX / "read.out").read_text()
    if stage >= 2:
        data = (FIX / "maps.trace").read_text()
        expected = (FIX / "maps.out").read_text()
        compare("range model", oracle.audit(data).encode(), expected.encode())
        yield data, expected
    if stage >= 3:
        data = (FIX / "reuse.trace").read_text()
        yield data, oracle.frames(oracle.immediate(data))
    if stage >= 4:
        data = (FIX / "paths.trace").read_text()
        yield data, oracle.folded(oracle.immediate(data))
        yield "folded\nrun empty", ""
    if stage >= 5:
        for name in ("reuse", "paths"):
            body = (FIX / f"{name}.trace").read_text().split("\n", 1)[1]
            yield "hot\n" + body, oracle.hot(oracle.immediate(body))
        yield "hot\nrun empty", "total 0 0\n"
    if stage >= 6:
        data = (FIX / "diff.trace").read_text()
        a, b = data.split("\n", 1)[1].split("\n---\n")
        for left, right in [(a, b), (b, a), (a, a), ("run empty", a)]:
            yield f"diff\n{left.rstrip()}\n---\n{right}", oracle.diff(left, right)
        yield "diff\nrun single", "error 0 1 pair\n"
    prefix = "read\nrun test\nthread 9 io\n"
    for line, reason in [
        ("sample 9 4294967296 1 2", "3 overflow"),
        ("sample 9 3 2 104", "6 missing"),
        ("sample 9 3 1 4294967296", "5 overflow"),
        ("sample 9 0 1 1", "3 weight"),
        ("sample 9 1 0", "4 depth"),
        ("sample 9 1 257", "4 depth"),
        ("sample 9 1 1 -1", "5 number"),
        ("sample 9 1 1 0 9", "6 extra"),
        ("thread 9 x", "2 duplicate"),
        ("sample 8 3 1 1", "2 thread"),
        ("map + 1 2 bad;name", "5 name"),
        ("map + 1 2 @12", "5 name"),
        ("map + 1 2 " + "a" * 65, "5 name"),
        ("map -", "3 missing"),
        ("map ?", "2 edit"),
    ]:
        yield prefix + line, f"error 3 {reason}\n"


def execute(command, data):
    return subprocess.run(command, input=data, stdout=subprocess.PIPE,
                          check=True, timeout=50).stdout


def compare(label, actual, expected):
    if actual != expected:
        delta = difflib.unified_diff(expected.decode().splitlines(True),
                                     actual.decode().splitlines(True), "expected", label)
        raise AssertionError("".join(delta)[:2500])


def run(engine, stage, tmp):
    fixtures = list(cases(stage))
    data = "\n%%\n".join(case.rstrip("\n") for case, _ in fixtures).encode() + b"\n"
    expected = "".join(reply + "%%\n" for _, reply in fixtures).encode()
    witness = tmp / "rust"
    subprocess.run(["rustc", "--edition=2024", HERE / "witness.rs", "-o", witness],
                   timeout=30, check=True)
    compare("rust", execute([witness], data), expected)
    cmd = [V, "run", HERE / "main.vva", *OPTIONS, "--engine", engine, *GRANTS]
    compare(engine, execute(cmd, data), expected)
    print(f"complete through {stage} | {engine} and Rust | {len(fixtures)}/{len(fixtures)} requests")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 7), required=True)
    args = parser.parse_args()
    Path("target").mkdir(exist_ok=True)
    with TemporaryDirectory(dir="target") as directory:
        run(args.engine, args.through, Path(directory))
