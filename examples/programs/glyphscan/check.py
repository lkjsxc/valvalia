"""Run one engine, comparing the complete transcript with independent answers."""
import argparse
from fractions import Fraction
import os
from pathlib import Path
import subprocess
import fixtures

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


def check(engine, stage):
    WORK.mkdir(parents=True, exist_ok=True)
    expected = ("\n".join(numbers())+"\n").encode()
    grants = ["--grant", "out"]
    source = HERE / "main.vva"
    data = b""
    if stage >= 2:
        grants += ["--grant", "input"]
        data = fixtures.envelope()
        model = WORK / "model"
        run(["rustc", HERE / "model.rs", "-o", model])
        expected += run([model], input=data)
    else:
        source = WORK / "main.vva"
        for name in ("fixed.vva", "probes.vva", "errors.vva", "font.vva"):
            (WORK / name).write_bytes((HERE / name).read_bytes())
        source.write_text("mod fixed; mod probes; mod errors; mod font;\n"
                          "pub fn main(mut out: Stdout) { probes::numbers(&mut out); }\n")
    (WORK / "expected").write_bytes(expected)
    actual = run([COMPILER, "run", source.relative_to(ROOT), "--engine", engine, *grants], input=data)
    (WORK / "actual").write_bytes(actual)
    if actual != expected:
        at = next((i for i, (x,y) in enumerate(zip(expected, actual)) if x != y),
                  min(len(expected), len(actual)))
        raise ValueError(f"byte {at} expected {expected[at:at+60]!r} got {actual[at:at+60]!r}")
    print(f"{engine} through {stage} complete {len(expected)} bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["native", "interpreter"])
    parser.add_argument("--through", type=int, required=True, choices=range(1, 3))
    args = parser.parse_args()
    check(args.engine, args.through)
