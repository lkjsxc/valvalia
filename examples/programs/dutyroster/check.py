"""Compare complete request streams with the reference and the Rust build."""
import argparse
import oracle
from difflib import unified_diff
import os
import shutil
from pathlib import Path
from subprocess import run, PIPE
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
INPUTS = HERE / "fixtures"
GRANTS = ["--grant", "input", "--grant", "out"]


def execute(cmd, data=b""):
    result = run(cmd, input=data, stdout=PIPE, stderr=PIPE, timeout=150)
    if result.returncode or result.stderr:
        raise SystemExit(f"{cmd} returned {result.returncode}\n{result.stderr.decode()}")
    return result.stdout


def compare(label, actual, expected):
    if actual != expected:
        delta = unified_diff(expected.decode().splitlines(True),
                             actual.decode().splitlines(True), "expected", label)
        raise SystemExit("".join(delta)[:2400])
    print(label, "PASS", len(expected), "bytes", flush=True)


def discard_test(engine, cmd, tmp):
    data = (INPUTS / "discard.in").read_bytes()
    expected = (INPUTS / "discard.out").read_bytes()
    compare(f"{engine} discard", execute(cmd, data), expected)

    copied = Path(tmp) / "mutant"
    copied.mkdir()
    for source in HERE.glob("*.vva"):
        shutil.copy(source, copied)
    worker = copied / "worker.vva"
    source = worker.read_text()
    site = "if decision.commit {"
    if source.count(site) != 1:
        raise SystemExit("discard branch has changed")
    worker.write_text(source.replace(site, "if true {"))
    mutated = [copied / "main.vva" if arg == HERE / "main.vva" else arg for arg in cmd]
    wrong = execute(mutated, data)
    # First apply the very same oracle, then require the specific divergence.
    try:
        compare("mutant", wrong, expected)
    except SystemExit as failure:
        print(f"{engine} mutant failed the discard oracle as expected\n{failure}")
    else:
        raise SystemExit("discard mutant escaped")
    changed = {(1, 0): (30, 90), (2, 0): (90, 150)}
    prediction = ["reject gap 0 30"] + oracle.show(changed, {1: "Ada", 2: "Ben"}, 0, 120)
    compare(f"{engine} exact mutant difference", wrong, oracle.lines(prediction))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True, choices=range(1, 14))
    args = parser.parse_args()
    compiler = Path(os.environ["VALVALIA_COMPILER"]).resolve()
    flags = ["--no-store", "--library-dir", compiler.parent / "library"]
    stages = [f"{n:02}" for n in range(1, min(11, args.through) + 1)]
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
    if args.through >= 10:
        data += (INPUTS / "eof.in").read_bytes()
        expected += (INPUTS / "eof.out").read_bytes()
    with TemporaryDirectory(dir=ROOT / "target") as tmp:
        rust = Path(tmp) / "rust"
        execute(["rustc", "--edition=2021", "-O", "-Adead_code", HERE / "compare.rs", "-o", rust])
        compare("rust", execute([rust], data), expected)
        cmd = [compiler, "run", HERE / "main.vva", *flags, "--engine", args.engine, *GRANTS]
        if args.through >= 13:
            cmd.extend(["--grant", "threads=4"])
        compare(f"{args.engine} through {args.through}", execute(cmd, data), expected)
        if args.through >= 9:
            discard_test(args.engine, cmd, tmp)
        if args.through >= 12:
            import mistakes
            mistakes.twins(args.engine, tmp, compiler, flags)
        if args.through >= 11:
            import speed
            speed.benchmark(args.engine, tmp, compiler, flags, rust)
        if args.through >= 13:
            import threads
            for label, command in [("rust", [rust]), (args.engine, cmd)]:
                compare(f"{label} framing", execute(command, (INPUTS / "13.in").read_bytes()),
                        (INPUTS / "13.out").read_bytes())
            threads.exercise(args.engine, tmp, compiler, flags, rust)
    print(f"complete {args.engine} stages {args.through}/{args.through}", flush=True)


if __name__ == "__main__":
    main()
