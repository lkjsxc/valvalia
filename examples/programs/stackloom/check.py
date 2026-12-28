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


REFUSALS = {
    "arena": "10:5: E_BRAND foreign arena handle",
    "native": "4:20: E_BORROW a boxed closure cannot hold a borrow",
    "object": "3:5: E_TYPE match is not exhaustive",
    "stack": "4:5: E_BORROW stack conflicts with exclusive borrow held by top",
    "thread": "6:5: E_BORROW interior mutable storage cannot cross par",
}


def controls(engine):
    for name, diagnostic in REFUSALS.items():
        bad = ROOT / "mistakes" / (name + ".bad.vva")
        good = ROOT / "mistakes" / (name + ".good.vva")
        result = subprocess.run([COMPILER, "check", bad, "--no-store"],
                                capture_output=True, text=True, timeout=45)
        if not result.returncode or f"{bad.name}:{diagnostic}" not in result.stderr:
            raise AssertionError((name, result))
        if invoke("run", good, "--engine", engine, "--no-store"):
            raise AssertionError(good)
    print(f"{engine} complete 5/5 refusals and 5/5 passing twins", flush=True)


BATCH = ["01-sum", "02-recursion", "03-accumulator", "04-heap",
         "05-open", "06-natives", "08-trace", "11-intern"]


def threads(engine):
    names = [f"{name}.loom" for name in BATCH]
    root = ROOT / "fixtures"
    expected = b"".join((root / f"{name}.out").read_bytes() for name in BATCH)
    Path("target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir="target") as tmp:
        ir = Path(tmp) / "batch.vvair"
        invoke("ir", ROOT / "batch.vva", "--no-store", "-o", ir)
        for stress in [[], ["--stress"]]:
            for width in [1, 4]:
                result = invoke("run", ir, "--engine", engine, "--grant", "args",
                                "--grant", "out", "--grant", f"files={root}",
                                "--grant", f"threads={width}", "--", *stress, *names)
                if result != expected:
                    raise AssertionError((width, stress, expected, result))
    print(f"{engine} complete 32/32 batch scripts at widths 1 and 4", flush=True)


def check(engine, stage, part):
    if stage >= 13 and part in ("all", "threads"):
        threads(engine)
    if part == "threads":
        if stage < 13:
            raise ValueError("threads start at stage 13")
        return
    if stage >= 12 and part in ("all", "controls"):
        controls(engine)
    if part == "controls":
        if stage < 12:
            raise ValueError("controls start at stage 12")
        return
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
        if not scripts:
            raise AssertionError("no fixtures selected")
        if part == "stress":
            if stage < 5:
                raise ValueError("stress starts at stage 5")
            names.insert(0, "--stress")
        elif stage >= 5 and part != "normal":
            names += ["--stress", *names]
            expected *= 2
        if stage >= 9 and part != "normal":
            fold = "fixtures/09-fold.loom"
            names += ["--plain", fold, "--dump", fold, "--fold", fold]
            expected += (ROOT / "fixtures/09-fold.out").read_bytes()
            expected += (ROOT / "fixtures/09-fold.list").read_bytes()
        if stage >= 11 and part != "normal":
            names.append("fixtures/11-slots.loom")
            expected += (ROOT / "fixtures/11-slots.list").read_bytes()
        if stage >= 4:
            names.insert(0, "--audit")
            expected = b"stale rejected\n" + expected
        result = invoke("run", ir, "--engine", engine, *grants, "--", *names)
        if result != expected:
            raise AssertionError((expected, result))
    both = stage >= 5 and part not in ("normal", "stress")
    count = len(scripts) * (2 if both else 1)
    print(f"{engine} {part} through {stage} complete {count}/{count}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True, choices=range(1, 14))
    parser.add_argument("--part", choices=["all", "scripts", "normal", "stress", "controls", "threads"], default="all")
    args = parser.parse_args()
    check(args.engine, args.through, args.part)
