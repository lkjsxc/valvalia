"""Check Build Slack against exhaustive source-to-sink paths."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent


def longest(rows, column):
    paths = []

    def visit(path, total):
        last = path[-1]
        total += rows[last][column]
        children = [i for i, row in enumerate(rows) if last in row[2:]]
        if not children:
            paths.append((total, path))
        for child in children:
            visit(path + [child], total)

    for i, row in enumerate(rows):
        if len(row) == 2:
            visit([i], 0)
    span = max((total for total, _ in paths), default=0)
    return span, {i for total, path in paths if total == span for i in path}


def oracle(data):
    rows = [list(map(int, line.split())) for line in data.splitlines()]
    old, before = longest(rows, 0)
    new, after = longest(rows, 1)
    return (f"old {old} new {new}\nentered {sorted(after - before)}\n"
            f"left {sorted(before - after)}\n").encode()


def cases():
    diamond = (HERE / "diamond.txt").read_bytes()
    reverse = b"\n".join(b" ".join([new, old, *deps])
                         for old, new, *deps in map(bytes.split, diamond.splitlines()))
    dense = "\n".join(" ".join(map(str, [99, 1, *range(i)])) for i in range(12))
    valid = {
        "tie breaks": diamond,
        "tie appears": reverse,
        "multiple sinks and isolated task": (HERE / "sinks.txt").read_bytes(),
        "unchanged times": b"2 2\n2 2\n3 3 1 0\n4 4\n",
        "isolated tie breaks": b"5 1\n5 5\n2 6\n",
        "single task": b"1\t99\r\n",
        "complete DAG": dense.encode(),
        "empty graph": b"",
    }
    for name, data in valid.items():
        yield name, data, oracle(data)
    invalid = {
        "zero duration": b"0 1\n",
        "duration too long": b"1 100\n",
        "missing field": b"1\n",
        "blank row": b"1 2\n\n",
        "bad number": b"1 a\n",
        "forward edge": b"1 1 1\n1 1\n",
        "self edge": b"1 1 0\n",
        "duplicate edge": b"1 1\n2 2 0 0\n",
        "too many tasks": b"1 1\n" * 13,
    }
    for name, data in invalid.items():
        yield name, data, b"invalid graph\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=["interpreter", "native"])
    engine = parser.parse_args().engine
    command = [os.environ.get("VALVALIA_COMPILER", "valvalia"), "run",
               HERE / "main.vva", "--engine", engine, "--grant", "input", "--grant", "out"]
    tests = list(cases())
    for done, (name, data, expected) in enumerate(tests):
        result = subprocess.run(command, input=data, stdout=subprocess.PIPE)
        if result.returncode or result.stdout != expected:
            sys.exit(f"{engine} failed {name} after {done}/{len(tests)} passes, "
                     f"exit {result.returncode}, expected {expected!r}, got {result.stdout!r}")
    print(f"{engine} complete, {len(tests)}/{len(tests)} cases passed")


if __name__ == "__main__":
    main()
