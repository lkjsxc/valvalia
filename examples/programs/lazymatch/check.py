"""Compare the command's complete output against an independent byte regex."""
import argparse
import os
from pathlib import Path
import re
import subprocess

HERE = Path(__file__).resolve().parent
CORE = [
    ("ab", ["", "a", "ab", "xba", "cabd"]),
    (".", ["", "A", "!", " ", "01"]),
    ("[a-cx]", ["x", "da", "d", "", "b"]),
    ("[^A-Z]+", ["ABC", "a", "aB", "", "9"]),
    ("a*b", ["aa", "b", "aaab", "acb", ""]),
    ("ab+c", ["ac", "abc", "abbc", "ab", "xabc"]),
    ("colou?r", ["colour", "color", "colo", "colouur", "xxcolor"]),
    ("ab|cd", ["a", "ab", "cd", "bc", "zcd"]),
    ("(a|b)*abbbb", ["ababbbb", "abbba", "abbbb", "bbabbbb", "b"]),
    ("(xy)+z?", ["x", "zy", "xyz", "xyxy", "zxxy"]),
    (r"a\.b", ["a.b", "axb", "ab", " a.b", ""]),
    ("(?i)[a-z]+99", ["XYZ99", "99", "x99", "Y9", "z999"]),
]


def cases(stage):
    for pattern, texts in CORE:
        for text in texts:
            yield [pattern, text], str(bool(re.search(pattern.encode(), text.encode()))).lower()


def run(engine, stage):
    rows = list(cases(stage))
    cmd = [os.environ["VALVALIA_COMPILER"], "run", str(HERE / "main.vva"),
           "--engine", engine, "--grant", "args", "--grant", "out", "--"]
    proc = subprocess.run(cmd + [s for args, _ in rows for s in args],
                          stdout=subprocess.PIPE, timeout=45, check=True)
    expected = "".join(answer + "\n" for _, answer in rows).encode()
    if proc.stdout != expected:
        lines = proc.stdout.decode().splitlines()
        for i, (args, want) in enumerate(rows):
            got = lines[i] if i < len(lines) else None
            if got != want:
                raise AssertionError((i, args, want, got))
        raise AssertionError(proc.stdout[len(expected):])
    print(f"{engine} through {stage} complete {len(rows)}/{len(rows)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("engine", choices=["native", "interpreter"])
    ap.add_argument("--through", required=True, type=int)
    opts = ap.parse_args()
    run(opts.engine, opts.through)
