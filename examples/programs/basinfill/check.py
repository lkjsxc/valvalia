"""Independent answers and bounded, sequential runs from the repository root."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

import histories
import mistakes
import mutant
import oracle
import parallel
import speed
import strips

HERE = Path(__file__).resolve().parent
V = Path(os.environ["VALVALIA_COMPILER"]).resolve()
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]
GRANTS = ["--grant", "input", "--grant", "out"]
FIX = HERE / "fixtures"
LATEST = 13


def call(argv, data=b"", limit=600):
    result = subprocess.run(argv, input=data, capture_output=True, timeout=limit)
    if result.returncode:
        raise RuntimeError(f"{argv} exited {result.returncode}\n{result.stderr.decode()[:3000]}")
    return result.stdout


def same(label, actual, expected):
    if actual != expected:
        i = next((i for i, (a, b) in enumerate(zip(actual, expected)) if a != b),
                 min(len(actual), len(expected)))
        raise AssertionError(f"{label} byte {i} got {actual[i:i+180]!r} expected {expected[i:i+180]!r}")


def request(mode, grid, area=1, commands=()):
    return "\n".join([f"{mode} {len(grid[0])} {len(grid)} {area}",
                      *(" ".join(map(str, row)) for row in grid), *commands])


def examples(stage):
    yield (FIX / "map.txt").read_text().strip(), (
        "map 3 2 4\nrow 0 [1, 2, 3]\nrow 1 [255, 0, 7]\n"
        "at west 1 0 3 255\nat last 1 2 5 7\n"), True
    for bad, reason in [
        ("map 0 1 1", "1 2 width"), ("map 3 -1 1", "1 3 height"),
        ("map 3 0 1", "1 3 height"), ("map 4096 2 1", "1 3 cells"),
        ("map 1 1 2", "1 4 area"), ("map 2 2 1\n1 2\n3", "3 2 row"),
        ("map 1 1 1\n3 2", "2 2 row"), ("map 1 1 1\n256", "2 1 ground"),
        ("map 1 1 1\n3\nask abc 1 0", "3 3 row-index"),
        ("map 1 1 1\n3\nask abc 0 1", "3 4 column"),
        ("map 1 1 1\n3\nask ? 0 0", "3 2 name"),
        ("map 1 1 1\n3" + "\nask Q 0 0" * 65, "67 1 commands"),
    ]:
        yield bad, f"error {reason}\n", False

    if stage >= 2:
        for w, h in [(1, 1), (1, 5), (5, 1), (2, 2), (4, 3)]:
            grid = [[0]*w for _ in range(h)]
            yield request("near", grid), oracle.near(grid), False

    if stage >= 3:
        for grid in terrain_cases():
            yield request("spill", grid), oracle.matrix("spill", oracle.threshold(grid), len(grid[0])), False

    if stage >= 4:
        yield from mutant.cases((FIX / "diagonal.txt").read_text(), oracle)
        for grid in terrain_cases():
            for area in (1, 4):
                yield request("fill", grid, area), oracle.fill(grid, area), False

    if stage >= 5:
        for grid in [*terrain_cases(), [[0]*3 for _ in range(3)]]:
            w = len(grid[0])
            cells = range(w*len(grid))
            queries = [f"ask c{i} {i//w} {i%w}" for i in cells]
            expected = "".join(oracle.route(grid, f"c{i}", i) for i in cells)
            yield request("route", grid, 1, queries), expected, False

    if stage >= 6:
        yield from histories.cases(request)

    if stage >= 7:
        yield from strips.tiles(request)

    if stage >= 8:
        yield from strips.rounds(request)

    if stage >= 9:
        yield from strips.audits(request)

    if stage >= 10:
        yield from strips.evidence(request)


def terrain_cases():
    yield [[6]*4 for _ in range(5)]
    yield [[6]*5, [6, 0, 0, 0, 6], [6, 0, 9, 0, 6], [6, 1, 0, 1, 6], [6]*5]
    yield [[255]]
    yield [[255]*3, [255, 0, 255], [255]*3]
    yield [[9, 9, 8, 9, 9], [7, 0, 3, 1, 5], [8, 9, 9, 9, 9]]
    yield [[3, 0, 7, 0]]
    yield [[2], [0], [255]]


def batch(cases):
    return ("".join(s + "\n.\n" for s, _, _ in cases).encode(),
            "".join(t + ".\n" for _, t, _ in cases).encode())


def check(engine, stage, tmp):
    cases = list(examples(stage))
    data, expected = batch(cases)
    cmd = [V, "run", HERE / "main.vva", *FLAGS, "--engine", engine, *GRANTS, "--grant", "threads=1"]
    same(engine, call(cmd, data), expected)
    if stage >= 4:
        small, correct = batch(list(mutant.cases((FIX / "diagonal.txt").read_text(), oracle)))
        cmd[2] = mutant.patch(HERE, tmp)
        mutant.compare(call(cmd, small), correct)
    rust = tmp / "witness"
    call(["rustc", "--edition=2021", "-O", HERE / "witness.rs", "-o", rust])
    valid = [case for case in cases if case[2]]
    data, expected = batch(valid)
    same("rust", call([rust], data), expected)
    if stage >= 11:
        speed.check(engine, rust, V, FLAGS, GRANTS, HERE, call, request)
    if stage >= 12:
        mistakes.check(engine, V, FLAGS, FIX, tmp, call, same)
    if stage >= 13:
        parallel.check(engine, V, FLAGS, GRANTS, HERE, tmp, call, same, request, batch, rust)
    print(f"{engine} through {stage} complete {len(cases)}/{len(cases)} histories, Rust {len(valid)}")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Checks require Python assertions")
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, LATEST + 1), default=LATEST)
    args = parser.parse_args()
    Path("target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir="target") as directory:
        check(args.engine, args.through, Path(directory))
