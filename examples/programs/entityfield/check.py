"""Compare a single batched invocation with two independent serial models."""
import argparse
import difflib
import os
from pathlib import Path
import subprocess
import tempfile

from reference import simulate

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
TARGET = ROOT / "target"


def compare(label, expected, actual):
    if actual != expected:
        diff = difflib.unified_diff(expected.splitlines(True), actual.splitlines(True),
                                    "expected", label, n=1)
        raise SystemExit("".join(diff)[:1500])


def run(cmd, text=""):
    return subprocess.run(cmd, cwd=ROOT, input=text, text=True, stdout=subprocess.PIPE,
                          check=True, timeout=40).stdout


def check(args, temp):
    files = sorted(f for f in (HERE / "fixtures").iterdir() if int(f.name[:2]) <= args.through)
    text = "".join("reset\n" + f.read_text() for f in files)
    expected = simulate(text)
    (temp / "expected").write_text(expected)
    rust = temp / "serial"
    run(["rustc", "--edition=2021", HERE / "oracle.rs", "-o", rust])
    compare("rust", expected, run([rust], text))
    command = [os.environ["VALVALIA_COMPILER"], "run", HERE / "main.vva",
               "--engine", args.engine, "--grant", "input", "--grant", "out"]
    compare(args.engine, expected, run(command, text))
    print(f"PASS {args.engine} through {args.through}, {len(files)} cases, "
          f"{len(expected.splitlines())} records agree with Python and Rust")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True)
    TARGET.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=TARGET) as tmp:
        check(parser.parse_args(), Path(tmp))
