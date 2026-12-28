"""Run one engine, comparing the complete transcript with independent answers."""
import argparse
from fractions import Fraction
import os
from pathlib import Path
import subprocess
import fixtures

MAX = 13
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
WORK = ROOT / "target/glyphscan"
COMPILER = os.environ["VALVALIA_COMPILER"]


def numbers():
    bound = 2**31
    values = [-bound, -98304, -96, -32, -1, 0, 1, 32, 96, 98304, bound-1]
    for n in values:
        for m in values:
            for unit in (64, 65536):
                x = Fraction(n, unit)
                row = [n+m, n-m, round(x*m), round(Fraction(n*unit, m)) if m else bound,
                       n//unit, -(-n//unit), int(x), round(x)]
                yield " ".join(str(i if -bound <= i < bound else bound) for i in row)


def run(cmd, **kw):
    return subprocess.run(cmd, cwd=ROOT, stdout=subprocess.PIPE, check=True,
                          timeout=50, **kw).stdout


def subset(name, stage):
    lines = (HERE / name).read_text().splitlines(True)
    dest = WORK / name
    dest.write_text("".join(line for line in lines if "// stage " not in line
                            or int(line.split("// stage ")[1]) <= stage))
    return dest


def check(engine, stage):
    WORK.mkdir(parents=True, exist_ok=True)
    expected = ("\n".join(numbers())+"\n").encode()
    grants = ["--grant", "out"]
    source = HERE / "main.vva"
    for module in HERE.glob("*.vva"):
        if module != source:
            (WORK / module.name).write_bytes(module.read_bytes())
    if stage < MAX:
        source = subset("main.vva", stage)
    data = b""
    if stage >= 2:
        grants += ["--grant", "input"]
        data = fixtures.envelope()
        model = WORK / "model"
        run(["rustc", "--edition=2021", "-Awarnings", subset("model.rs", stage), "-o", model])
        expected += run([model], input=data)
        data = b"GSQ" + data
        if stage >= 5:
            sampled = expected
            block = sampled.split(b"MASK\n")[1][:192]
            if block[:60]+block[102:] != bytes(fixtures.cover()):
                raise ValueError("Rust disagrees with exact shapes")
    else:
        source = WORK / "main.vva"
        modules = source.read_text().split("pub fn main")[0]
        source.write_text(modules + "pub fn main(mut out: Stdout) { probes::numbers(&mut out); }\n")
    (WORK / "expected").write_bytes(expected)
    actual = run([COMPILER, "run", source.relative_to(ROOT), "--engine", engine, *grants], input=data)
    (WORK / "actual").write_bytes(actual)
    if actual != expected:
        at = next((i for i, (x,y) in enumerate(zip(expected, actual)) if x != y),
                  min(len(expected), len(actual)))
        raise ValueError(f"byte {at} expected {expected[at:at+60]!r} got {actual[at:at+60]!r}")
    if stage >= 10:
        data = fixtures.page()
        (WORK / "sample.gp").write_bytes(data)
        reference = run([model], input=data)
        image = run([COMPILER, "run", source.relative_to(ROOT), "--engine", engine, *grants], input=data)
        (WORK / "expected.pgm").write_bytes(reference)
        (WORK / f"{engine}.pgm").write_bytes(image)
        if image != reference:
            raise ValueError(f"PGM mismatch {image[:40]!r}")
        print(f"page matched {len(image)} bytes")
    if stage >= 11:
        import speed
        speed.measure(engine, 200000, run, COMPILER, HERE, WORK, split=stage > 11)
    if stage >= 12:
        import twins
        twins.controls(WORK, COMPILER, engine)
    if stage >= 13:
        for height in (7, 16):
            result = run([COMPILER, "run", (HERE / "bands.vva").relative_to(ROOT),
                          "--engine", engine, *grants, "--grant", "threads=2"],
                         input=height.to_bytes(2, "little")+data)
            if result != image:
                raise ValueError(f"split mismatch {height} rows")
            print(f"{height}-row bands matched {len(image)} bytes")
    print(f"{engine} through {stage} complete {len(expected)} bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["native", "interpreter"])
    parser.add_argument("--through", type=int, required=True, choices=range(1, MAX+1))
    args = parser.parse_args()
    check(args.engine, args.through)
