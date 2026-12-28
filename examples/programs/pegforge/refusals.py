"""Generate each ownership violation from its checked-in passing twin."""
from pathlib import Path
import subprocess

FIXTURES = Path(__file__).resolve().parent / "fixtures"
CASES = {
    "local": ("&input[..1]", "&local[..1]", "E0515"),
    "mutation": ("    let size = result.len();\n    input.push('x');",
                 "    input.push('x');\n    let size = result.len();", "E0502"),
    "callback": ("&long[..]", "&short[..]", "E0597"),
    "alias": ("&mut other", "&mut input", "E0499"),
    "move": ("install(rule.clone())", "install(rule)", "E0382"),
}


EXPECTED = {
    "local": "1:1: E_BORROW local conflicts with shared borrow",
    "mutation": "5:5: E_BORROW input conflicts with shared borrow",
    "alias": "6:18: E_BORROW input conflicts with exclusive borrow",
    "callback": "4:5: E_BORROW short conflicts with shared borrow",
    "move": "7:25: E_MOVE rule is uninitialized or moved",
}


def run(compiler, work):
    for name, (before, after, rust_code) in CASES.items():
        twin = (FIXTURES / f"{name}.vva").read_text()
        assert twin.count(before) == 1
        for valid, source in [(True, twin), (False, twin.replace(before, after))]:
            file = work / f"{name}_case.vva"
            file.write_text(source)
            for command in ([compiler, "check", file],
                            ["rustc", "--edition=2021", "--emit=metadata", "-Awarnings",
                             "-o", work / "case.rmeta", file]):
                proc = subprocess.run(command, capture_output=True, text=True, timeout=10)
                diagnostic = proc.stderr + proc.stdout
                expected = EXPECTED[name] if command[0] == compiler else f"error[{rust_code}]"
                if valid and proc.returncode != 0:
                    raise SystemExit(f"{name} passing twin refused: {diagnostic}")
                if not valid and (proc.returncode != 1 or expected not in diagnostic):
                    raise SystemExit(f"{name} expected {expected!r}: {diagnostic}")
    print("5 ownership pairs PASS valvalia and Rust", flush=True)
