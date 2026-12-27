"""Check one engine against a rotating deque and a deliberately unfair edit."""

import argparse
from collections import deque
from itertools import product
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "main.vva"
TRIPLES = ["".join(t) for t in product("01234567", repeat=3)]
# Prefixes leave the cursor at 0, 1 and 2. Entries give winners for masks 0..7.
DECISIONS = {"": "-0102010", "1": "-0112211", "2": "-0102222"}
PAIRS = [prefix + str(mask) for prefix in DECISIONS for mask in range(8)]
LONG = ["7010352046070132" * 2, "1" * 32, "2" * 32, "4" * 32]
EDGES = ["", "7" * 33, "18", "7"]
DEMO = (HERE / "demo.in").read_text().splitlines()
CASES = TRIPLES + PAIRS + LONG + EDGES + DEMO


def oracle(line):
    if len(line) > 32 or any(c not in "01234567" for c in line):
        return "invalid"
    order = deque(range(3))
    items = [deque(range(1, 33)) for _ in order]
    ticks = []
    for mask in map(int, line):
        if mask == 0:
            ticks.append(f"idle>{order[0]}")
            continue
        while not mask & (1 << order[0]):
            order.rotate(-1)
        winner = order.popleft()
        order.append(winner)
        ticks.append(f"{winner}/{items[winner].popleft()}>{order[0]}")
    return " ".join(ticks)


def waits(line, trace):
    """Keep unfinished waits at the end of a line, too."""
    pending = [0, 0, 0]
    longest = [0, 0, 0]
    for mask, tick in zip(map(int, line), trace.split(), strict=True):
        for p in range(3):
            if not mask & (1 << p) or tick.startswith(f"{p}/"):
                pending[p] = 0
            elif not tick.startswith("idle"):
                pending[p] += 1
                longest[p] = max(longest[p], pending[p])
    return longest


def run(engine, source):
    compiler = os.environ.get("VALVALIA_COMPILER", "target/valvalia")
    cmd = [compiler, "run", source, "--engine", engine, "--grant", "input", "--grant", "out"]
    # No final LF, so the last case also checks EOF handling.
    result = subprocess.run(cmd, input="\n".join(CASES).encode(), stdout=subprocess.PIPE,
                            check=True)
    rows = result.stdout.decode("ascii").split("\n")
    if rows.pop() != "" or len(rows) != len(CASES):
        raise ValueError(f"expected {len(CASES)} LF-terminated rows, got {len(rows)}")
    return rows


def check(engine):
    expected = [oracle(line) for line in CASES]
    if "\n".join(map(oracle, DEMO)) + "\n" != (HERE / "demo.out").read_text():
        raise ValueError("demo output differs from the deque")
    rows = run(engine, SOURCE)
    for line, actual, want in zip(CASES, rows, expected):
        if actual != want:
            raise ValueError(f"{line!r} produced {actual!r}, expected {want!r}")

    traces = dict(zip(CASES, rows))
    for prefix, winners in DECISIONS.items():
        for mask, winner in enumerate(winners):
            tick = traces[prefix + str(mask)].split()[-1]
            if not tick.startswith("idle>" if winner == "-" else winner + "/"):
                raise ValueError(f"wrong decision after {prefix!r} for mask {mask}")
    for line, row in zip(CASES, rows):
        if row != "invalid" and max(waits(line, row)) > 2:
            raise ValueError(f"wait exceeded two grants on {line}")
    if waits("777", traces["777"])[2] != 2:
        raise ValueError("producer 2 did not wait through two grants on 777")

    source = SOURCE.read_text()
    advance = "cursor = (winner + 1) % 3;"
    if source.count(advance) != 1:
        raise ValueError("expected one cursor update to change")
    with TemporaryDirectory() as scratch:
        wrong = Path(scratch) / "main.vva"
        wrong.write_text(source.replace(advance, advance + " if winner == 0 { cursor = 0; }"))
        changed = run(engine, wrong)
    failures = [line for line, got, want in zip(CASES, changed, expected) if got != want]
    bad = changed[TRIPLES.index("333")]
    if "333" not in failures or bad != "0/1>0 0/2>0 0/3>0" or waits("333", bad)[1] != 3:
        raise ValueError(f"missing predicted unfair result on 333, got {bad!r}")
    print(f"{engine} complete {len(rows)}/{len(CASES)} rows, 512 triples, 24 decisions, "
          f"max wait 2 (777), wrong version differed on {len(failures)} rows (333 wait 3)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=("interpreter", "native"))
    engine = parser.parse_args().engine
    try:
        check(engine)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"{engine} failed checking {len(CASES)} rows per version, {error}")
