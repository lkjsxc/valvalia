"""Introduce one lifetime or move error per runnable shared-source twin."""
from pathlib import Path
import os
import subprocess

HERE = Path(__file__).resolve().parent
# Swap adjacent lines of the passing specimen, using 1-based line numbers.
CASES = {
    "cache": (5, "5:5", "E_BORROW", "E0502"),
    "history": (13, "13:10", "E_BORROW", "E0505"),
    "refs": (5, "5:16", "E_BORROW", "E0499"),
    "writer": (7, "8:5", "E_MOVE", "E0382"),
    "filter": (4, "4:10", "E_BORROW", "E0505"),
}


def run(engine, work):
    compiler = os.environ["VALVALIA_COMPILER"]
    rustc = os.environ.get("RUSTC", str(Path.home() / ".cargo/bin/rustc"))
    for name, (line, site, code, rust_code) in CASES.items():
        good = HERE / "fixtures" / "borrows" / (name + ".vva")
        source = good.read_text().splitlines(keepends=True)
        source[line-1], source[line] = source[line], source[line-1]
        bad = work / f"bad_{name}.vva"
        bad.write_text("".join(source))
        binary = work / f"twin_{name}"
        for expected, cmd in [
            (f"{bad.name}:{site}: error[{rust_code}]", [rustc, "--edition=2021",
                "--error-format=short", bad, "-o", binary]),
            (f"{bad.name}:{site}: {code} ", [compiler, "check", bad]),
        ]:
            proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  text=True, timeout=30)
            if proc.returncode != 1 or expected not in proc.stdout:
                raise AssertionError(f"expected {expected}, exit {proc.returncode}: {proc.stdout}")
        subprocess.run([rustc, "--edition=2021", good, "-o", binary], check=True, timeout=30)
        subprocess.run([binary], check=True, timeout=10)
        subprocess.run([compiler, "run", good, "--engine", engine], check=True, timeout=30)
        print(f"{name} refused at {site} with {code}/{rust_code}, both twins passed", flush=True)
