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


def simulate(state, moves):
    a, b, x, y = state
    a, b = advance((a, b), moves)
    events = "".join(name for i, name in enumerate("AB")
                     if a + 1 == b and moves[i] == "hit" and moves[1-i] != "guard")
    return (a, b, x + ("A" in events), y + ("B" in events)), events or "-"


def render(state, points):
    return " ".join(map(str, (*state, points)))


def exact(data):
    tick, state = 0, (2, 3, 0, 0)
    for line_no, line in enumerate(data.splitlines(), 1):
        w = line.split()
        def error(field, reason):
            return f"error {line_no} {field} {reason}\n"
        if len(line.encode()) > 512:
            yield error(1, "line-limit")
        elif not w:
            yield error(1, "missing")
        elif w == ["exact"]:
            tick, state = 0, (2, 3, 0, 0)
        elif w[0] != "play":
            yield error(1, "command")
        elif len(w) != 3:
            yield error(min(4, len(w)+1), "extra" if len(w)>3 else "missing")
        elif any(a not in ACTIONS for a in w[1:]):
            yield error(2 if w[1] not in ACTIONS else 3, "action")
        elif tick >= 256:
            yield error(1, "tick-limit")
        else:
            tick += 1
            state, events = simulate(state, w[1:])
            yield f"tick {tick} {render(state, events)}\n"


def fixture(name):
    return (HERE / "fixtures" / (name + ".txt")).read_text()


def check(args, work):
    rust = work / "witness"
    run(["rustc", "--edition=2021", "-O", HERE / "witness.rs", "-o", rust])
    cmd = [V, "run", HERE / "main.vva", *FLAGS, "--engine", args.engine,
           "--grant", "out", "--grant", "input"]
    rows = "".join(arena())
    compare("Rust arena", run([rust]), rows)
    data = "arena\n"
    if args.through >= 2:
        data += fixture("exact") + "x"*513 + "\n\nexact\n" + "play idle idle\n"*257
        rows += "".join(exact("\n" + data.split("\n", 1)[1]))[len("error 1 1 missing\n"):]
    compare("duel", run(cmd, data), rows)
    print(f"{args.engine} through {args.through} complete, 525/525 arena rows with Rust")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 3), required=True)
    args = parser.parse_args()
    (ROOT / "target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "target") as temp:
        check(args, Path(temp))
