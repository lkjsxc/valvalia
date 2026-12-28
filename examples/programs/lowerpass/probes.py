"""Run identical source bodies through both ownership checkers."""
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parent / "probes"
# Pin the operation that first violates the loan. An unrelated parse or type
# refusal would otherwise count as a successful negative test.
CASES = {
    "uses": ("E0502", "E_BORROW", 7),
    "growth": ("E0502", "E_BORROW", 5),
    "exclusive": ("E0499", "E_BORROW", 5),
    "stale": ("E0505", "E_BORROW", 11),
    "capture": ("E0505", "E_BORROW", 4),
}


def reject(command, code, location):
    proc = subprocess.run(command, capture_output=True, text=True, timeout=15)
    text = proc.stderr + proc.stdout
    if proc.returncode == 0 or code not in text or not re.search(location, text):
        raise AssertionError(f"{command} wanted {code} at {location}\n{text[:800]}")


def check(compiler, engine, tmp, run):
    for name, (rust_code, vva_code, line) in CASES.items():
        bad = str(ROOT / f"{name}.vva")
        good = str(ROOT / f"{name}_ok.vva")
        rust = ["rustc", "--edition=2021", "-o", str(tmp / "twin")]
        reject(rust + [bad], rust_code, rf"{name}\.vva:{line}:")
        reject([compiler, "check", bad], vva_code, rf"{name}\.vva:{line}:\d+: {vva_code}")
        run(rust + [good])
        run([str(tmp / "twin")])
        run([compiler, "run", good, "--engine", engine])
        print(f"{name} rejected {rust_code} / {vva_code} line {line}, both twins passed")
