"""Cumulative script comparisons. All temporary sources stay under target."""
import argparse
import difflib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
V = Path(os.environ["VALVALIA_COMPILER"])
RUST = shutil.which("rustc") or Path.home() / ".cargo/bin/rustc"


def run(cmd, data="", timeout=45):
    result = subprocess.run(cmd, input=data, text=True, stdout=subprocess.PIPE,
                            cwd=ROOT, timeout=timeout)
    result.check_returncode()
    return result.stdout


def witness(work):
    # Use the same parser with Rust's own type checker and standard library.
    for path in HERE.glob("*.vva"):
        src = path.read_text()
        if path.stem == "main":
            src = src.split("pub fn main(")[0] + """
fn main() {
    let text = std::io::read_to_string(std::io::stdin()).unwrap();
    print!("{}", script(&text));
}
"""
        (work / path.with_suffix(".rs").name).write_text(src)
    exe = work / "rust"
    run([RUST, "--edition=2021", "-Awarnings", work / "main.rs", "-o", exe])
    return exe


def compare(label, expected, got):
    if got != expected:
        diff = difflib.unified_diff(expected.splitlines(True), got.splitlines(True),
                                    "expected", label, n=1)
        raise AssertionError("".join(diff)[:2000])


def fixtures(stage):
    root = HERE / "fixtures"
    return (root / "positions.in").read_text(), (root / "positions.out").read_text()


def check(args, work):
    data, expected = fixtures(args.through)
    compare("rust", expected, run([witness(work)], data))
    cmd = [V, "run", HERE / "main.vva", "--no-store", "--library-dir", V.parent / "library",
           "--engine", args.engine, "--grant", "input", "--grant", "out"]
    compare(args.engine, expected, run(cmd, data))
    return len(expected.splitlines())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=("interpreter", "native"))
    parser.add_argument("--through", type=int, choices=range(1, 2), default=1)
    args = parser.parse_args()
    target = ROOT / "target"
    target.mkdir(exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(dir=target) as tmp:
            count = check(args, Path(tmp))
    except Exception as e:
        print(f"failed {args.engine} through {args.through}, 0 complete runs, {e}")
        raise
    print(f"complete {args.engine} + Rust, stages 1..{args.through}, {count} output rows")
