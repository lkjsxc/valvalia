"""Check precise refusal causes on shared Rust and valvalia input."""
from pathlib import Path
import subprocess

CASES = {
    "escape": ("4:5: E_BORROW", "E0597"),
    "waker": ("6:10: E_BORROW", "E0505"),
    "join": ("8:18: E_MOVE", "E0382"),
    "queue": ("8:18: E_BORROW", "E0499"),
    "message": ("8:16: E_MOVE", "E0382"),
}


def rejected(cmd, reason):
    process = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, timeout=30)
    if process.returncode != 1 or reason not in process.stdout:
        raise SystemExit(f"expected {reason}, got {process.returncode}\n{process.stdout}")


def verify(compiler, dest, engine, run):
    source = Path(__file__).resolve().parent / "ownership"
    for name, (location, rust_code) in CASES.items():
        bad = source / f"{name}.vva"
        good = source / "pass" / bad.name
        binary = dest / name
        rustc = ["rustc", "--edition=2021", "-o", binary]
        rejected([compiler, "check", bad, "--no-store"], f"{bad.name}:{location}")
        rejected([*rustc, bad], f"error[{rust_code}]")
        run(*rustc, good)
        run(binary)
        run(compiler, "run", good, "--engine", engine, "--no-store")
        print(f"{name} {location} and {rust_code}, twins passed", flush=True)
