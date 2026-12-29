"""Run one engine against the same batches as the Rust comparison."""
import threads
import mistakes
import oracle
import audit
import argparse
import difflib
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
FIX = HERE / "fixtures"


def cases(through):
    if through >= 4:
        yield from oracle.exhaustive()
    if through >= 5:
        yield from oracle.paths()
    if through >= 6:
        book, projects = oracle.mixed()
        yield "usage", oracle.batch("report", book, projects), oracle.report(book, projects) + ".\n"
    if through >= 7:
        book, projects = oracle.rehearsal()
        yield "eager", oracle.batch("report", book, projects), oracle.report(book, projects) + ".\n"
        assert (FIX / "07.out").read_text().endswith(oracle.report(book, projects) + ".\n")
    if through >= 8:
        book = {("app", 1): [("lib", 1, 2)], ("lib", 1): [], ("lib", 2): []}
        projects = [(n, [("app", 1, 1), ("lib", i, i)], {}, "lib")
                    for i, n in enumerate(("old", "new"), 1)]
        yield "independent", oracle.batch("report", book, projects), oracle.report(book, projects) + ".\n"
        assert (FIX / "08.out").read_text().endswith(oracle.report(book, projects) + ".\n")
    if through >= 10:
        book = {}
        for v in (1, 2):
            book["app", v] = [("codec", 1, 2)]
            book["codec", v] = [("io", v, v)]
            book["io", v] = []
        roots = [("app", 2, 2)]
        projects = [("upgrade", roots, {"app": 1, "codec": 1, "io": 1}, "io"),
                    ("dropped", roots, {}, ""), ("empty", [], {}, ""),
                    ("impossible", [("gone", 1, 1)], {}, "")]
        expected = oracle.report(book, projects, {"dropped"}) + ".\n"
        assert (FIX / "10.out").read_text().endswith(expected)
        active = [p for p in projects if p[0] != "dropped"]
        yield "survivors", oracle.batch("report", book, active), oracle.report(book, active) + ".\n"
    if through >= 11:
        assert (FIX / "11.out").read_text() == oracle.speed(0) + oracle.speed(48)
    for n in range(1, through + 1):
        if n == 12:  # separate source acceptance and refusal tests
            continue
        base = FIX / f"{n:02}"
        yield base.name, base.with_suffix(".in").read_text(), base.with_suffix(".out").read_text()
    yield "bytes", "list\n" + " " * 8186 + "\n.\nlist\n" + " " * 8187 + "\n.\n", ".\nerror bytes-limit\n.\n"
    yield "names", "list\n" + "".join(f"release n{i} 1\n" for i in range(13)) + ".\n", "error 14 9 packages-limit\n.\n"
    yield "edges", "list\nrelease a 1" + " a 1 1" * 97 + "\n.\n", "error 2 589 edges-limit\n.\n"
    yield "versions", "list\n" + "".join(f"release x {i}\n" for i in range(1, 26)) + ".\n", "error 26 11 releases-limit\n.\n"


def execute(argv, data=""):
    result = subprocess.run(argv, cwd=ROOT, input=data.encode(), stdout=subprocess.PIPE, timeout=90)
    result.check_returncode()
    return result.stdout.decode()


def compare(label, actual, expected):
    if actual != expected:
        diff = difflib.unified_diff(expected.splitlines(), actual.splitlines(), "expected", label, n=2)
        raise AssertionError("\n".join(list(diff)[:60]))


def run(engine, through, work):
    compiler = Path(os.environ["VALVALIA_COMPILER"]).resolve()
    flags = ["--no-store", "--library-dir", compiler.parent / "library"]
    source = HERE / "main.vva"
    if through >= 13:
        ir = work / "plan.vvair"
        execute([compiler, "ir", source, *flags, "-o", ir])
        source = ir
    program = [compiler, "run", source, *flags, "--engine", engine,
               "--grant", "input", "--grant", "out"]
    witness = work / "witness"
    execute(["rustc", "--edition=2021", "-Adead_code", HERE / "witness.rs", "-o", witness])
    batches = list(cases(through))
    data = "".join(x for _, x, _ in batches)
    expected = "".join(x for _, _, x in batches)
    compare("Rust", execute([witness], data), expected)
    observed = execute(program, data)
    compare(engine, observed, expected)
    audit.audit(observed)
    if through >= 13:
        threads.verify(compiler, flags, ir, work, engine, witness, execute, compare)
    if through >= 12:
        mistakes.run(compiler, engine, work)
    print(f"complete through={through} engine={engine} Rust=match sets={len(batches)} "
          f"batches={expected.splitlines().count('.')} bytes={len(expected)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True, choices=range(1, 14))
    args = parser.parse_args()
    target = ROOT / "target"
    target.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target) as tmp:
        run(args.engine, args.through, Path(tmp))
