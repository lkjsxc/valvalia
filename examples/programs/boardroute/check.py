"""Run from the repository root. One input line and one complete reply per case."""
import argparse
import os
from pathlib import Path
import subprocess

import oracle

HERE = Path(__file__).resolve().parent
WORK = Path("target/boardroute")
V = Path(os.environ["VALVALIA_COMPILER"]).resolve()
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]
GRANTS = ["--grant", "input", "--grant", "out"]


def run(argv, data=b""):
    return subprocess.run(argv, input=data, stdout=subprocess.PIPE,
                          check=True, timeout=45).stdout


def cases(stage):
    for i in range(1, stage+1):
        group = (HERE / "fixtures" / f"{i:02}.txt").read_text().splitlines()
        if not group:
            raise AssertionError(f"empty stage {i}")
        yield from group
        if i == 4:
            for mask in range(64):
                cells = "." + "".join("#" if mask >> bit & 1 else "." for bit in range(6)) + "."
                yield f"find {cells[:2]}/{cells[2:4]} {cells[4:6]}/{cells[6:]} A:0:7"


def lines(rows):
    return "".join(s + "\n" for s in rows).encode()


def compare(label, data, got, expected):
    if got != expected:
        actual = got.splitlines()
        for i, want in enumerate(expected.splitlines()):
            found = actual[i] if i < len(actual) else None
            if found != want:
                raise AssertionError((label, i, data.splitlines()[i], want, found))
        raise AssertionError(f"{label} extra output or missing newline")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True, choices=range(1, 5))
    args = parser.parse_args()
    WORK.mkdir(exist_ok=True, parents=True)
    rows = list(cases(args.through))
    data = lines(rows)
    expected = lines(map(oracle.answer, rows))
    (WORK / "expected.txt").write_bytes(expected)
    (WORK / "input.txt").write_bytes(data)
    total = len(rows) * 2
    done = 0
    try:
        model = WORK / "model"
        run(["rustc", "--edition=2021", "-O", HERE / "model.rs", "-o", model])
        compare("rust", data, run([model], data), expected)
        done += len(rows)
        cmd = [V, "run", HERE / "main.vva", *FLAGS, "--engine", args.engine, *GRANTS]
        compare(args.engine, data, run(cmd, data), expected)
        done += len(rows)
        if not total or done != total:
            raise AssertionError("incomplete")
    finally:
        print(f"through {args.through} Rust + {args.engine} expected={total} "
              f"completed={done} missing={total-done} "
              f"{'complete' if done and done == total else 'failed'}")


if __name__ == "__main__":
    main()
