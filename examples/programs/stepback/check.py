"""Compare complete transcripts, one compiler invocation for a suite of sessions."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
FIX = HERE / "fixtures"
ROOT = HERE.parents[2]
COMPILER = Path(os.environ["VALVALIA_COMPILER"]).resolve()
FLAGS = ["--no-store", "--library-dir", COMPILER.parent / "library"]
HEAD = "symbols f x y g\n"
RECUR = (FIX / "recursive.trace").read_text()


def cases(n):
    yield "rows", RECUR + "script\n" + (FIX / "rows.script").read_text(), (FIX / "rows.out").read_text()
    yield "integer", HEAD + "7 1 enter g\n7 2 set x -9223372036854775808\nscript\nrows\n", (
        "1 7 1 enter g\n2 7 2 set x -9223372036854775808\n")
    for source, loc in [
        ("symbols f f", "1 3 name"), ("symbols 3", "1 2 name"),
        ("symbols f\n0 1 enter h", "2 4 name"), ("symbols\n8 1 return", "2 1 thread"),
        ("symbols\n0 0 return", "2 2 line"), ("symbols\n0 xx return", "2 2 number"),
        ("symbols x\n1 1 set x 9223372036854775808", "2 5 number"),
        ("symbols\n0 1 return extra", "2 3 event"),
    ]:
        yield loc, source + "\nscript\nrows\n", f"error {loc}\n"
    yield "queries", HEAD + "script\n" + "rows\n"*513, "error 515 1 queries\n"


def run(cmd, data=b"", timeout=45):
    return subprocess.run(cmd, input=data, stdout=subprocess.PIPE, check=True, timeout=timeout).stdout


def verify(which, suite, actual):
    groups = actual.split(b".\n")
    for i, (label, _, want) in enumerate(suite):
        got = groups[i].decode() if i < len(groups) else ""
        if got != want or i >= len(groups)-1:
            diff = next((j for j, (a, b) in enumerate(zip(got, want)) if a != b), min(len(got), len(want)))
            raise ValueError(f"{which} case {i} {label} at {diff} expected {want[diff:diff+120]!r} got {got[diff:diff+120]!r}")
    if len(groups) != len(suite)+1 or groups[-1]:
        raise ValueError(f"{which} extra output")


def check(engine, n, tmp):
    suite = list(cases(n))
    completed = 0
    try:
        if not suite:
            raise ValueError("no cases")
        data = "".join(src+"%%\n" for _, src, _ in suite).encode()
        expected = "".join(out+".\n" for _, _, out in suite).encode()
        (tmp / "expected").write_bytes(expected)
        model = tmp / "model"
        run(["rustc", "--edition=2021", HERE/"model.rs", "-o", model])
        verify("Rust", suite, run([model], data))
        command = [COMPILER, "run", HERE/"main.vva", *FLAGS, "--engine", engine,
                   "--grant", "input", "--grant", "out"]
        verify(engine, suite, run(command, data))
        completed = len(suite)
        print(f"Rust and {engine} matched {len(expected)} bytes")
    finally:
        state = "complete" if completed and completed == len(suite) else "failed (see exception)"
        print(f"through {n} {engine} expected {len(suite)} completed {completed} results {completed} "
              f"missing {len(suite)-completed} {state}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True, choices=range(1, 2))
    args = parser.parse_args()
    (ROOT / "target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"target") as name:
        check(args.engine, args.through, Path(name))
