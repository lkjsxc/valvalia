"""Compile each refusal independently, then execute its passing twin."""
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent / "controls"
# source location, valvalia diagnostic and cause, Rust control
CASES = {
    "evict": ("6:5", "E_BORROW", "frames conflicts", "E0502"),
    "escape": ("1:1", "E_BORROW", "local conflicts", "E0515"),
    "overwrite": ("4:5", "E_BORROW", "history", "E0502"),
    "moved": ("6:13", "E_MOVE", "packet.data", "E0382"),
    "alias": ("5:34", "E_BORROW", "exclusive borrow", "E0499"),
    "output": ("4:5", "E_AUTHORITY", "par cannot transfer", None),
}


def refuse(command, expected, cause):
    proc = subprocess.run(command, capture_output=True, timeout=60)
    text = (proc.stderr + proc.stdout).decode(errors="replace")
    assert proc.returncode > 0, (command, proc.returncode)
    assert any(expected in line and cause in line for line in text.splitlines()), text


def check(v, options, engine, work, run):
    rust = 0
    for name, (site, code, cause, rust_code) in CASES.items():
        source = ROOT / (name + ".vva")
        twin = ROOT / (name + "_ok.vva")
        refuse([v, "check", source, *options], f"{source.name}:{site}: {code}", cause)
        grants = ["--grant", "out"] if name == "output" else []
        result = run([v, "run", twin, *options, "--engine", engine, *grants])
        assert result == (b"row\n" if grants else b"")
        if rust_code:
            if name == "alias":
                source, twin = source.with_suffix(".rs"), twin.with_suffix(".rs")
            flags = ["rustc", "--edition=2021", "--error-format=short"]
            refuse([*flags, source, "--emit", "metadata", "-o", work / "bad.rmeta"],
                   f"error[{rust_code}]", source.name)
            run([*flags, twin, "-o", work / "good"])
            assert run([work / "good"]) == b""
            rust += 1
        print(name, code, site, rust_code or "valvalia only", flush=True)
    assert len(CASES) == 6 and rust == 5
    print(f"PASS {engine} 6/6 refusal pairs and Rust {rust}/5 complete", flush=True)
