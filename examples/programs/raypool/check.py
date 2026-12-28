"""Cumulative differential checks. Run from the repository root."""
import argparse
import math
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
COMPILER = os.environ["VALVALIA_COMPILER"]


def run(cmd, data=""):
    p = subprocess.run(cmd, input=data, capture_output=True, text=True, timeout=45)
    if p.returncode:
        raise RuntimeError(f"{cmd}\n{p.stderr}\n{p.stdout[-500:]}")
    return p.stdout


def compare(got, want):
    rows = got.splitlines()
    expected = want.splitlines()
    for n, (a, b) in enumerate(zip(rows, expected), 1):
        if a == b:
            continue
        if b.startswith("beam ") and a.split()[:2] == b.split()[:2] and len(a.split()) == 3:
            if math.isclose(int(a.split()[2]), float(b.split()[2]), rel_tol=1e-9, abs_tol=1):
                continue
        if b.startswith("hit ") and a.split()[:2] == b.split()[:2] and len(a.split()) == 3:
            if math.isclose(float(a.split()[2]), float(b.split()[2]), rel_tol=1e-9, abs_tol=1e-9):
                continue
        if b.split()[0] in {"owned", "borrow", "ray"}:
            left, right = a.split(), b.split()
            if len(left) == len(right) and left[0] == right[0] and all(
                math.isfinite(float(x)) and math.isclose(
                    float(x), float(y), rel_tol=1e-9, abs_tol=1e-9)
                for x, y in zip(left[1:], right[1:])
            ):
                continue
        raise AssertionError(f"row {n} expected {b!r}, got {a!r}")
    assert len(rows) == len(expected), (len(rows), len(expected))


def cases(stage):
    data = "vectors\n"
    if stage >= 2:
        data += (HERE / "fixtures/camera.txt").read_text() + "a" * 513 + "\n"
    if stage >= 3:
        data += (HERE / "fixtures/sphere.txt").read_text()
    if stage >= 4:
        data += (HERE / "fixtures/triangle.txt").read_text()
    if stage >= 5:
        data += (HERE / "fixtures/tree.txt").read_text()
    return data


def check(engine, stage, tmp):
    oracle = tmp / "oracle"
    run(["rustc", "--edition=2021", HERE / "oracle.rs", "-o", oracle])
    data = cases(stage)
    want = run([oracle], data)
    cmd = [COMPILER, "run", HERE / "main.vva", "--engine", engine,
           "--grant", "input", "--grant", "out"]
    got = run(cmd, data)
    compare(got, want)
    if stage >= 2:
        rays = [list(map(float, r.split()[1:])) for r in got.splitlines() if r.startswith("ray ")]
        assert all(abs(math.hypot(*d) - 1) < 1e-9 for d in rays)
        assert math.dist(rays[0], [-2/math.sqrt(17), 2/math.sqrt(17), 3/math.sqrt(17)]) < 1e-9
    print(f"PASS {engine} through {stage} ({len(want.splitlines())} rows)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True)
    args = parser.parse_args()
    (ROOT / "target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "target") as folder:
        check(args.engine, args.through, Path(folder))
