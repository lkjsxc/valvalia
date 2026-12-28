"""Cumulative differential checks. Run from the repository root."""
import argparse
import math
import os
import shutil
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
COMPILER = os.environ["VALVALIA_COMPILER"]


def run(cmd, data=""):
    p = subprocess.run(cmd, input=data, capture_output=True, text=True, timeout=900)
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
    if stage >= 6:
        data += (HERE / "fixtures/shadow.txt").read_text()
    if stage >= 7:
        data += (HERE / "fixtures/reflect.txt").read_text()
    if stage >= 8:
        data += (HERE / "fixtures/samples.txt").read_text()
    if stage >= 9:
        data += (HERE / "fixtures/tiles.txt").read_text()
    if stage >= 10:
        data += (HERE / "fixtures/jobs.txt").read_text()
    if stage >= 11:
        data += (HERE / "fixtures/speed.txt").read_text()
    return data


def coverage(text):
    rows = iter(text.splitlines())
    for row in rows:
        if not row.startswith("frame "):
            continue
        width, height, side, jobs = map(int, row.split()[1:])
        owners = {}
        job = 0
        for top in range(0, height, side):
            for left in range(0, width, side):
                assert next(rows) == f"job {job} 1"
                for y in range(top, min(top + side, height)):
                    for x in range(left, min(left + side, width)):
                        pixel = y * width + x
                        assert pixel not in owners
                        owners[pixel] = job
                job += 1
        assert job == jobs and len(owners) == width * height
        for i in range(width * height):
            assert next(rows).split()[:4] == ["pixel", str(i), str(owners[i]), "1"]


def shadow_control(cmd, oracle, tmp):
    data = (HERE / "fixtures/shadow.txt").read_text()
    expected = run([oracle], data)
    assert expected.splitlines() == ["light 9 0 204 102 51", "light 9 8 0 0 0"]
    compare(run(cmd, data), expected)
    scratch = tmp / "mutant"
    scratch.mkdir()
    for path in HERE.glob("*.vva"):
        shutil.copy(path, scratch)
    path = scratch / "lighting.vva"
    code = path.read_text()
    assert code.count("high: distance,") == 1
    path.write_text(code.replace("high: distance,", "high: f64::INFINITY,"))
    edited = cmd.copy()
    edited[2] = scratch / "main.vva"
    got = run(edited, data)
    assert got.splitlines() == ["light 9 4 0 0 0", "light 9 8 0 0 0"], got
    try:
        compare(got, expected)
    except AssertionError as exc:
        print("shadow control rejected", exc)
    else:
        raise AssertionError("unbounded shadow passed")


def ownership(engine, tmp):
    refusals = {
        "once": ("5:16: E_MOVE job", "E0382"),
        "tile": ("4:5: E_BORROW tile", "E0597"),
        "guard": ("9:10: E_BORROW guard", "E0505"),
        "sender": ("7:16: E_MOVE sender.slots", "E0382"),
        "exclusive": ("10:23: E_BORROW first", "E0499"),
    }
    for key, (location, rust_code) in refusals.items():
        source = (HERE / "ownership" / f"{key}.vva").read_text()
        path = tmp / f"{key}.vva"
        rust = ["rustc", "--edition=2021", "--emit=metadata", path, "-o", tmp / "case.rmeta"]
        path.write_text(source.replace("// good: ", ""))
        run(rust)
        run([COMPILER, "run", path, "--engine", engine])
        path.write_text(source.replace("// bad: ", ""))
        for cmd, reason in ((rust, f"error[{rust_code}]"),
                            ([COMPILER, "check", path], f"{key}.vva:{location}")):
            p = subprocess.run(cmd, text=True, capture_output=True, timeout=30)
            assert p.returncode > 0 and reason in p.stderr + p.stdout, (cmd, reason, p)
    print(f"{engine} 5 passing twins and 5 located refusals matched Rust", flush=True)


def check(engine, stage, tmp, mutant):
    oracle = tmp / "oracle"
    run(["rustc", "--edition=2021", HERE / "oracle.rs", "-o", oracle])
    data = cases(stage)
    want = run([oracle], data)
    cmd = [COMPILER, "run", HERE / "main.vva", "--engine", engine,
           "--grant", "clock", "--grant", "input", "--grant", "out"]
    if mutant:
        shadow_control(cmd, oracle, tmp)
        return
    if stage >= 12:
        ownership(engine, tmp)
    got = run(cmd, data)
    if stage >= 11:
        rows = got.splitlines()
        times = [int(r.split()[1]) for r in rows if r.startswith("elapsed ")]
        assert len(times) == 3 and min(times) > 0
        print(engine, "miss shadow reflect ns", *times, flush=True)
        got = "".join(r + "\n" for r in rows if not r.startswith("elapsed "))
    compare(got, want)
    coverage(got)
    if stage >= 2:
        rays = [list(map(float, r.split()[1:])) for r in got.splitlines() if r.startswith("ray ")]
        assert all(abs(math.hypot(*d) - 1) < 1e-9 for d in rays)
        assert math.dist(rays[0], [-2/math.sqrt(17), 2/math.sqrt(17), 3/math.sqrt(17)]) < 1e-9
    print(f"PASS {engine} through {stage} ({len(want.splitlines())} rows)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True)
    parser.add_argument("--mutant", action="store_true")
    args = parser.parse_args()
    (ROOT / "target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "target") as folder:
        check(args.engine, args.through, Path(folder), args.mutant)
