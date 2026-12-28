"""Shared Rust and valvalia programs, with one live mistake in each bad file."""
import os
from pathlib import Path
import subprocess

PROBES = Path(__file__).resolve().parent / "probes"
# Match the first error, including the source location. An unrelated
# parse or type error must never count as rejecting an invalid loan.
CASES = {
    "growth": ("5:5: E_BORROW store conflicts", "E0499", "5:5"),
    "velocity": ("4:18: E_BORROW velocity conflicts", "E0499", "4:18"),
    "event": ("5:5: E_BORROW event conflicts", "E0597", "7:33"),
    "command": ("6:5: E_MOVE request.target", "E0382", "6:5"),
    "world": ("2:1: E_BORROW temporary conflicts", "E0515", "4:5"),
}


def refused(cmd, first, site):
    result = subprocess.run(cmd, text=True, capture_output=True, timeout=30)
    message = result.stderr + result.stdout
    if result.returncode <= 0 or not message.startswith(first) or site not in message:
        raise SystemExit(f"expected {first} at {site}, got {result.returncode} {message}")


def check_probes(engine, temp, run):
    compiler = os.environ["VALVALIA_COMPILER"]
    binary = temp / "twin"
    rust = ["rustc", "-Awarnings", "--edition=2021", "--crate-name", "probe", "-o", binary]
    for case, (diagnostic, code, site) in CASES.items():
        good = PROBES / (case + ".good.vva")
        bad = PROBES / (case + ".bad.vva")
        refused([compiler, "check", bad], f"{bad}:{diagnostic}", bad.name)
        refused(rust + [bad], f"error[{code}]", f"{bad.name}:{site}")
        run(rust + [good])
        run([binary])
        run([compiler, "run", good, "--engine", engine])
    print(f"{engine} and Rust rejected all {len(CASES)} mistakes and ran all twins")
