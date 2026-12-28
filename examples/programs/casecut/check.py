"""Independent wire and decision checks. Invoke from the repository root."""
import argparse
import os
from pathlib import Path
import subprocess as sp
import tempfile

HERE = Path(__file__).resolve().parent
FIX = HERE / "fixtures"
CC = Path(os.environ["VALVALIA_COMPILER"]).resolve()
COMMON = ["--no-store", "--library-dir", CC.parent / "library"]
TESTS = []


def stage(test):
    TESTS.append(test)
    return test


def capture(cmd, text=""):
    p = sp.run(cmd, input=text, text=True, capture_output=True, timeout=18)
    if p.returncode:
        raise RuntimeError(f"{cmd} exited {p.returncode}: {p.stderr[:2000]} {p.stdout[-200:]}")
    return p.stdout


def compare(actual, expected):
    if actual != expected:
        a, b = actual.splitlines(), expected.splitlines()
        i = next((j for j, pair in enumerate(zip(a, b)) if pair[0] != pair[1]), min(len(a), len(b)))
        raise AssertionError(f"row {i+1}: {a[i:i+2]!r} expected {b[i:i+2]!r}")


class Checks:
    def __init__(self, directory, engine):
        self.root = directory
        self.engine = engine
        self.rust = directory / "witness"
        capture(["rustc", "--edition=2021", "-O", HERE / "witness.rs", "-o", self.rust])
        self.cmd = self.compile(HERE)
        self.count = 0

    def compile(self, source):
        ir = self.root / (source.name + ".vvair")
        capture([CC, "ir", source / "main.vva", *COMMON, "-o", ir])
        return [CC, "run", ir, *COMMON, "--engine", self.engine, "--grant", "input", "--grant", "out"]

    def check(self, text, expected, rust=None):
        if rust is not None:
            compare(capture([self.rust, rust], text), expected)
        compare(capture(self.cmd, text), expected)
        self.count += 1


@stage
def cases(c):
    c.check((FIX/"probe.txt").read_text(), (FIX/"probe.out").read_text(), "probe")
    for bad in ["a", "afg1", "FF"]:
        c.check(f"probe 1 {bad}\n", "error hex\n", "probe")
    for reply, reason in [("", "eof"), ("say 2 0 0 pass\n", "identity"),
                          ("say 1 0 1 invalid\n", "identity"), ("say 1 0 0 fail XX\n", "verdict")]:
        c.check("probe 1 00\n" + reply, "ask 1 0 0 00\nerror " + reason + "\n", "probe")
    for text, reason in [("probe 1 00", "eof"), ("probe 01 01\n", "number"),
                         ("probe 1 " + "00"*4097 + "\n", "limit"),
                         ("probe 1  00\n", "syntax"), ("probe 1 \x00\n", "syntax")]:
        c.check(text, "error " + reason + "\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, len(TESTS)+1), default=len(TESTS))
    args = parser.parse_args()
    Path("target").mkdir(exist_ok=True)
    done = count = 0
    try:
        with tempfile.TemporaryDirectory(dir="target") as directory:
            c = Checks(Path(directory), args.engine)
            for test in TESTS[:args.through]:
                test(c)
                if c.count == count:
                    raise AssertionError(f"no results from {test.__name__}")
                done += 1
                count = c.count
    finally:
        state = "complete" if done == args.through else "failed (see exception)"
        print(f"{args.engine} {done}/{args.through} stages {count} checks {state}", flush=True)


if __name__ == "__main__":
    main()
