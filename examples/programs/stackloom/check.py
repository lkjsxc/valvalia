"""Run from the repository root. All compiler outputs go under target/."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

from reference import evaluate

ROOT = Path(__file__).resolve().parent
COMPILER = os.environ["VALVALIA_COMPILER"]


def invoke(*args):
    return subprocess.run([COMPILER, *args], check=True, stdout=subprocess.PIPE,
                          timeout=155).stdout


def check(engine, stage):
    scripts = sorted(f for f in (ROOT / "fixtures").glob("*.loom")
                     if int(f.name[:2]) <= stage)
    if stage >= 10:
        scripts.extend(sorted((ROOT / "speed").glob("*.loom")))
    expected = bytearray()
    for script in scripts:
        data = script.with_suffix(".out").read_bytes()
        pure = script.parent.name == "speed" and script.stem in ("fib", "reduced")
        actual = evaluate(script.read_text(), pure).encode()
        if data != actual:
            raise AssertionError((script, data, actual))
        expected.extend(data)
    Path("target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir="target") as tmp:
        ir = Path(tmp) / "loom.vvair"
        invoke("ir", ROOT / "main.vva", "--no-store", "-o", ir)
        grants = ["--grant", "args", "--grant", "out", "--grant", f"files={ROOT}"]
        names = [str(f.relative_to(ROOT)) for f in scripts]
        if stage >= 5:
            names += ["--stress", *names]
            expected *= 2
        if stage >= 9:
            fold = "fixtures/09-fold.loom"
            names += ["--plain", fold, "--dump", fold, "--fold", fold]
            expected += (ROOT / "fixtures/09-fold.out").read_bytes()
            expected += (ROOT / "fixtures/09-fold.list").read_bytes()
        if stage >= 11:
            names.append("fixtures/11-slots.loom")
            expected += (ROOT / "fixtures/11-slots.list").read_bytes()
        if stage >= 4:
            names.insert(0, "--audit")
            expected = b"stale rejected\n" + expected
        result = invoke("run", ir, "--engine", engine, *grants, "--", *names)
        if result != expected:
            raise AssertionError((expected, result))
    count = len(scripts) * (2 if stage >= 5 else 1)
    print(f"{engine} through {stage} complete {count}/{count}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True, choices=range(1, 12))
    args = parser.parse_args()
    check(args.engine, args.through)
