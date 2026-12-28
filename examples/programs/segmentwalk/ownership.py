"""Require located ownership refusals on the same source as rustc."""
import subprocess

# Invalid line in valvalia, checker code and Rust error.
CASES = {
    "header": (5, "E_BORROW", "E0502"),
    "writers": (4, "E_BORROW", "E0499"),
    "state": (11, "E_MOVE", "E0382"),
    "iterator": (7, "E_BORROW", "E0597"),
    "timer": (4, "E_BORROW", "E0597"),
    "ring": (7, "E_BORROW", "E0502"),
}


def expect(command, error=None):
    result = subprocess.run(command, capture_output=True, text=True, timeout=30)
    text = result.stderr + result.stdout
    if error is None:
        if result.returncode != 0:
            raise SystemExit(f"valid twin failed: {command}\n{text}")
    elif result.returncode <= 0 or error not in text:
        raise SystemExit(f"missing refusal {error}: {command}\n{text}")


def check(folder, work, compiler, engine):
    for stem, (line, checker, rust) in CASES.items():
        source = folder / "ownership" / (stem + ".vva")
        twin = source.with_suffix(".ok.vva")
        rustc = ["rustc", "--edition=2021", "--crate-name", "trial",
                 "--emit", "metadata", "-o", work / "trial.rmeta"]
        expect([*rustc, source], f"error[{rust}]")
        expect([*rustc, twin])
        expect([compiler, "check", source], f"{source.name}:{line}:")
        expect([compiler, "run", source, "--engine", engine], f": {checker} ")
        expect([compiler, "run", twin, "--engine", engine])
        print(f"{stem} {checker} line {line}, Rust {rust}, twin PASS", flush=True)
