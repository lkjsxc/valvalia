"""From the repository root, run check.py ENGINE --through N."""
import argparse
import difflib
from itertools import permutations
import os
from pathlib import Path
import subprocess
import tempfile

from oracle import expected
from refusals import check_contracts
from threads import exercise
from workload import workload

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
V = Path(os.environ["VALVALIA_COMPILER"]).resolve()
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]
GRANTS = ["--grant", "input", "--grant", "out"]


def execute(cmd, script=""):
    p = subprocess.run(cmd, cwd=ROOT, input=script, text=True, capture_output=True, timeout=45)
    if p.returncode:
        raise SystemExit(f"{cmd} exited {p.returncode}\n{p.stderr[:3000]}")
    return p.stdout


def compare(label, want, got):
    if want != got:
        delta = difflib.unified_diff(want.splitlines(True), got.splitlines(True),
                                     "expected", label, n=2)
        raise SystemExit("".join(delta)[:3000])


def schedules():
    for order in permutations((1, 2, 3)):
        for settlement in ("sell", "cancel"):
            yield ("product apple 100\nsingle A apple 40\nsingle B apple 25\n"
                   "scan 1 apple\nscan 2 apple\nscan 3 apple\nbegin 2 1 3\n"
                   + "".join(f"deliver {i}\n" for i in order)
                   + "finish\n"
                   + "".join(f"{settlement} {i}\n" for i in (3, 1, 2)))


def suite(n):
    scripts = [(HERE / f"fixtures/{i:02}.txt").read_text() for i in range(1, n + 1)]
    if n >= 10:
        scripts.extend(schedules())
    if n >= 11:
        for kind in ("contested", "disjoint"):
            for mode in ("fresh", "cached"):
                scripts.append(workload(kind, mode, 2))
    if n >= 13:
        scripts.append((HERE / "fixtures/serials.txt").read_text())
    return "reset\n".join(scripts)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True, choices=range(1, 14))
    args = parser.parse_args()
    script = suite(args.through)
    assert len(script.encode()) <= 65536
    want = expected(script)
    (ROOT / "target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "target") as work:
        temp = Path(work)
        (temp / "expected.txt").write_text(want)
        rust = temp / "comparison"
        execute(["rustc", "--edition=2021", HERE / "comparison.rs", "-o", rust])
        if args.through == 13:
            exercise(HERE, V, FLAGS, GRANTS, args.engine, temp, script, want, rust,
                     execute, compare)
        else:
            compare("rust", want, execute([rust], script))
            cmd = [V, "run", HERE / "main.vva", *FLAGS, "--engine", args.engine,
                   *GRANTS, "--grant", "threads=1"]
            compare(args.engine, want, execute(cmd, script))
        if args.through >= 12:
            check_contracts(V, FLAGS, args.engine, temp)
        print(f"PASS through {args.through} {args.engine} + rust, "
              f"{len(script.splitlines())} commands, {len(want.splitlines())} rows")


if __name__ == "__main__":
    main()
