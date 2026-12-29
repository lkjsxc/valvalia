"""Cumulative checks from the repository root, one engine per invocation."""
import argparse
import shapes
import stream
import oracle
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic

HERE = Path(__file__).resolve().parent
MAIN = (HERE / "main.vva").relative_to(Path.cwd())
V = Path(os.environ["VALVALIA_COMPILER"]).resolve()
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]
GRANTS = ["--grant", "input", "--grant", "out"]
SMALL = "v 0 0 0\nv 1 0 0\nv 0 1 0\n"


def models():
    yield "model 0 1\n" + (HERE / "fixtures/triangle.obj").read_text(), (
        "model 3 1\nv -64 0 1\nv 64 0 2\nv 0 2 -1\nf 6 3 2 1\n")
    yield "model 0 1\nv\u20030 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3#π", (
        "model 3 1\nv 0 0 0\nv 1 0 0\nv 0 1 0\nf 4 1 2 3\n")
    for obj, error in [
        ("# empty", "0 no-faces"), ("\nvn 0 0 0", "2 record"),
        ("v 0 0", "1 arity"), ("v 0.0 2 4", "1 integer"),
        ("v 65 0 0", "1 coordinate"), ("v 0 -65 1", "1 coordinate"),
        ("v 99999999999999999999 0 0", "1 integer"),
        (SMALL + "f 1 2 3 4", "4 arity"), (SMALL + "f 1/2 2 3", "4 integer"),
        (SMALL + "f 1 3 1", "4 repeated-index"),
        (SMALL + "f 0 1 2", "4 reference"), (SMALL + "f -1 1 2", "4 reference"),
        (SMALL + "f 4 1 2\nv 0 0 1", "4 reference"),
        (SMALL + "v 2 0 0\nf 1 2 4", "5 zero-area"),
        ("v 0 0 1\n" * 513, "513 vertex-limit"),
        (SMALL + "f 1 2 3\n" * 1025, "1028 face-limit"),
    ]:
        yield "model 0 1\n" + obj, "error " + error + "\n"
    for args in ["-65 1", "0 65", "0 0", "63 2", "0 -1"]:
        yield "model " + args + "\n" + SMALL, "error 0 layers\n"


def run(argv, data="", timeout=180):
    result = subprocess.run(argv, input=data.encode(), capture_output=True, timeout=timeout)
    if result.returncode or result.stderr:
        raise RuntimeError((argv, result.returncode, result.stderr.decode()[:2000]))
    return result.stdout.decode()


def compare(argv, cases):
    data = "\n%%\n".join(src for src, _ in cases)
    expected = "".join(answer + ".\n" for _, answer in cases)
    actual = run(argv, data)
    if actual != expected:
        at = next((i for i, (x, y) in enumerate(zip(expected, actual)) if x != y),
                  min(len(expected), len(actual)))
        raise AssertionError((argv[0], at, expected[max(0, at-60):at+150],
                              actual[max(0, at-60):at+150]))
    return actual


def check(engine, through, tmp):
    rust = tmp / "witness"
    run(["rustc", "--edition=2021", "-O", HERE / "witness.rs", "-o", rust])
    cases = list(models())
    if through >= 3:
        cases.extend(oracle.sections())
    if through >= 7:
        cases.extend(oracle.routes())
    compare([rust], cases)
    if through >= 2:
        cases.extend(shapes.faults())
    if through >= 4:
        cases.extend(shapes.chains())
    if through >= 5:
        cases.extend(oracle.contours())
    if through >= 6:
        cases.extend(oracle.fills())
    if through >= 8:
        cases.extend(oracle.sweeps())
    if through >= 9:
        cases.extend(stream.steps())
    if through >= 10:
        cases.extend(stream.streams())
    if through >= 13:
        import inspect_layers
        cases.extend(inspect_layers.cases())
    program = [V, "run", MAIN, *FLAGS, "--engine", engine, *GRANTS]
    compare(program, cases)
    if through >= 6:
        import mutant
        mutant.challenge(tmp, run, program, MAIN)
    if through >= 11:
        import speed
        ir = tmp / "main.vvair"
        run([V, "ir", MAIN, *FLAGS, "-o", ir])
        speed.compare(run, [ir if arg == MAIN else arg for arg in program], rust, engine)
    total = len(cases) + (2 if through >= 11 else 0)
    if through >= 12:
        import ownership
        total += ownership.check(run, V, FLAGS, engine, tmp)
    if through >= 13:
        import threaded
        total += threaded.check(run, compare, V, ir, FLAGS, GRANTS, engine, tmp, rust)
    return total


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True, choices=range(1, 14))
    args = parser.parse_args()
    started = monotonic()
    Path("target").mkdir(exist_ok=True)
    try:
        if not __debug__:
            raise RuntimeError("run without Python optimization so all assertions execute")
        with TemporaryDirectory(dir="target") as folder:
            n = check(args.engine, args.through, Path(folder))
    except BaseException:
        print(f"{args.engine} stages 1..{args.through} failed {monotonic()-started:.3f}s", flush=True)
        raise
    print(f"{args.engine} stages 1..{args.through} complete {n} cases {monotonic()-started:.3f}s")
