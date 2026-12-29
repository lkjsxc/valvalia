"""Independent full-history oracle and driver for Rollback Duel."""
import argparse
import itertools
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
V = Path(os.environ["VALVALIA_COMPILER"]).resolve()
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]
ACTIONS = ["idle", "left", "right", "hit", "guard"]


def advance(pos, actions):
    tentative = tuple(max(0, min(6, p + (a == "right") - (a == "left")))
                      for p, a in zip(pos, actions))
    return tentative if tentative[0] < tentative[1] else pos


def arena():
    for pos in itertools.combinations(range(7), 2):
        for moves in itertools.product(ACTIONS, repeat=2):
            yield "%d %d\n" % advance(pos, moves)


def run(cmd, data="", timeout=25):
    p = subprocess.run(cmd, cwd=ROOT, input=data, capture_output=True, text=True,
                       timeout=timeout)
    if p.returncode or p.stderr:
        raise SystemExit(f"{cmd} exited {p.returncode}\n{p.stderr[:2000]}\n{p.stdout[:300]}")
    return p.stdout


def compare(label, got, expected):
    if got != expected:
        for i, (x, y) in enumerate(itertools.zip_longest(
                got.splitlines(True), expected.splitlines(True)), 1):
            if x != y:
                raise SystemExit(f"{label} line {i}\nexpected {y!r}\nreceived {x!r}")
        raise SystemExit(label)


def check(args, work):
    rust = work / "witness"
    run(["rustc", "--edition=2021", "-O", HERE / "witness.rs", "-o", rust])
    cmd = [V, "run", HERE / "main.vva", *FLAGS, "--engine", args.engine,
           "--grant", "out"]
    rows = "".join(arena())
    compare("Rust arena", run([rust]), rows)
    compare("arena", run(cmd), rows)
    print(f"{args.engine} through {args.through} complete, 525/525 arena rows with Rust")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 2), required=True)
    args = parser.parse_args()
    (ROOT / "target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "target") as temp:
        check(args, Path(temp))
