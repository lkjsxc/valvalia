"""From the repository root, run check.py ENGINE --through N."""
import argparse
import difflib
import os
from pathlib import Path
import subprocess
import tempfile

from oracle import expected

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


def suite(n):
    return "reset\n".join((HERE / f"fixtures/{i:02}.txt").read_text()
                           for i in range(1, n + 1))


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
        compare("rust", want, execute([rust], script))
        cmd = [V, "run", HERE / "main.vva", *FLAGS, "--engine", args.engine, *GRANTS]
        compare(args.engine, want, execute(cmd, script))
        print(f"PASS through {args.through} {args.engine} + rust, "
              f"{len(script.splitlines())} commands, {len(want.splitlines())} rows")


if __name__ == "__main__":
    main()
