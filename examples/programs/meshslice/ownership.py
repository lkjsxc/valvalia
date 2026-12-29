"""Match six precise refusal locations and run the neighbouring legal forms."""
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).parent / "fixtures/ownership"
CASES = [
    ("alias", "8:18: E_BORROW a conflicts with exclusive", "E0499", 6),
    ("remove", "4:5: E_BORROW paths conflicts with shared", "E0502", 4),
    ("grow", "4:5: E_BORROW vertices conflicts with shared", "E0502", 6),
    ("local", "1:1: E_BORROW scratch conflicts with shared", "E0515", 7),
    ("twice", "5:15: E_MOVE layer is uninitialized or moved", "E0382", 2),
    ("mesh", "8:48: E_BORROW mesh conflicts with exclusive", "E0502", 4),
]


def witness(source, tmp, expected_error):
    text = source.read_text()
    if source.stem.startswith("mesh"):
        # par has no Rust spelling. Join the same two calls in a scope.
        arms = re.search(r"par \{ (.+), (.+) \}",text)
        pair = """std::thread::scope(|scope| {
            let left = scope.spawn(|| LEFT);
            let right = scope.spawn(|| RIGHT);
            (left.join().unwrap(), right.join().unwrap())
        })"""
        text = text.replace(arms[0], pair.replace("LEFT", arms[1]).replace("RIGHT",arms[2]))
    command = ["rustc", "--edition=2021", "-Awarnings", "--crate-type=lib",
               "--emit=metadata", "-o", tmp/"check.rmeta", "-"]
    result = subprocess.run(command, input=text, text=True, capture_output=True, timeout=20)
    if expected_error:
        assert result.returncode == 1 and f"error[{expected_error}]" in result.stderr, result.stderr
    else:
        assert result.returncode == 0, result.stderr


def check(run, compiler, flags, engine, tmp):
    for name, diagnostic, code, value in CASES:
        bad = ROOT/f"{name}.vva"
        good = ROOT/f"{name}_ok.vva"
        witness(bad, tmp, code)
        witness(good, tmp, None)
        result = subprocess.run([compiler, "check", bad, *flags], capture_output=True,
                                timeout=45, text=True)
        assert result.returncode > 0 and f"{bad.name}:{diagnostic}" in result.stderr, result.stderr
        assert run([compiler, "run", good, *flags, "--engine", engine]) == f"{value}\n"
        print("ownership", name, diagnostic, code, "twin", value, flush=True)
    return len(CASES)*2
