"""Compare complete request streams with the reference and the Rust build."""
import argparse
import oracle
from difflib import unified_diff
import os
from pathlib import Path
from subprocess import run, PIPE
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
INPUTS = HERE / "fixtures"
GRANTS = ["--grant", "input", "--grant", "out"]


def execute(cmd, data=b""):
    result = run(cmd, input=data, stdout=PIPE, stderr=PIPE, timeout=45)
    if result.returncode or result.stderr:
        raise SystemExit(f"{cmd} returned {result.returncode}\n{result.stderr.decode()}")
    return result.stdout


def compare(label, actual, expected):
    if actual != expected:
        delta = unified_diff(expected.decode().splitlines(True),
                             actual.decode().splitlines(True), "expected", label)
        raise SystemExit("".join(delta)[:2400])
    print(label, "PASS", len(expected), "bytes", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True, choices=range(1, 8))
    args = parser.parse_args()
    compiler = Path(os.environ["VALVALIA_COMPILER"]).resolve()
    flags = ["--no-store", "--library-dir", compiler.parent / "library"]
    stages = [f"{n:02}" for n in range(1, args.through + 1)]
    data = b"".join((INPUTS / (s + ".in")).read_bytes() for s in stages)
    expected = b"".join((INPUTS / (s + ".out")).read_bytes() for s in stages)
    if args.through >= 2:
        more, answers = oracle.clock_matrix()
        data += more
        expected += answers
    if args.through >= 7:
        more, answers = oracle.pairs()
        data += more
        expected += answers
    with TemporaryDirectory(dir=ROOT / "target") as tmp:
        rust = Path(tmp) / "rust"
        execute(["rustc", "--edition=2021", "-O", "-Adead_code", HERE / "compare.rs", "-o", rust])
        compare("rust", execute([rust], data), expected)
        cmd = [compiler, "run", HERE / "main.vva", *flags, "--engine", args.engine, *GRANTS]
        compare(f"{args.engine} through {args.through}", execute(cmd, data), expected)


if __name__ == "__main__":
    main()
