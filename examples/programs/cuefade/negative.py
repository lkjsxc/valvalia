"""Pair each expected refusal with a runnable success at the same site."""
from pathlib import Path
import subprocess
import re

HERE = Path(__file__).resolve().parent / "mistakes"
CASES = {
    "temporary": ("E_BORROW", 2, "E0515", 3),
    "table": ("E_BORROW", 5, "E0502", 3),
    "exclusive": ("E_BORROW", 4, "E0499", 5),
    "once": ("E_MOVE", 7, "E0382", 14),
    "batch": ("E_MOVE", 6, "E0382", 4),
    "join": ("E_OBLIGATION", 2, None, 12),
}


def rust(tmp):
    count = 0
    for name, (_, _, code, value) in CASES.items():
        if code is None:
            continue
        for good in (True, False):
            key = name + ("_ok" if good else "")
            source = (HERE / (key + ".vva")).read_text()
            body = source.replace("fn main()", "fn witness()")
            unit = tmp / (key + ".rs")
            unit.write_text(body + '\nfn main() { println!("{}", witness()); }\n')
            binary = tmp / key
            result = subprocess.run(["rustc", "--edition=2024", "-Awarnings", unit, "-o", binary],
                                    capture_output=True, text=True, timeout=15)
            if good:
                if result.returncode or subprocess.check_output([binary], timeout=5) != f"{value}\n".encode():
                    raise ValueError(f"rustc failed twin {key} {result.stderr}")
            elif result.returncode != 1 or re.findall(r"error\[(E\d+)\]", result.stderr) != [code]:
                raise ValueError(f"rustc wanted {code} for {key}, got {result.stderr}")
            count += 1
    print(f"rustc shared forms expected=10 completed={count} missing={10-count}")
    if count != 10:
        raise ValueError("missing Rust comparison")


def run_pairs(compiler, flags, engine, tmp):
    names = set()
    for name, (code, line, _, value) in CASES.items():
        for stem, target in [(name, f"reject {code} {line}"), (name+"_ok", f"value {value}")]:
            names.add(stem)
            if (HERE / (stem+".vva")).read_text().splitlines()[0] != "// expect: " + target:
                raise ValueError(f"changed expectation for {stem}")
    if {p.stem for p in HERE.glob("*.vva")} != names or len(names) != 12:
        raise ValueError("incomplete negative fixtures")
    rust(tmp)
    result = subprocess.run([compiler, "test", HERE, *flags, "--jobs", "1", "--engine", engine],
                            capture_output=True, text=True, timeout=180)
    report = result.stdout + result.stderr
    print(report, end="")
    if result.returncode or not re.search(r"\b12 cases, 12 route checks, 0 pending", report):
        raise ValueError(f"incomplete compiler pairs on {engine}")
    print(f"{engine} mistakes expected=12 completed=12 missing=0")
