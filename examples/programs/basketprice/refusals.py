"""Negative controls use exact diagnostic sites on the documented pin."""
from pathlib import Path
import subprocess

CONTRACTS = Path(__file__).resolve().parent / "contracts"
CASES = {
    "receipt": ("6:10: E_BORROW rules conflicts", "E0505"),
    "edit": ("5:5: E_BORROW basket conflicts", "E0502"),
    "send": ("6:21: E_MOVE plan is uninitialized or moved", "E0382"),
    "early": ("8:17: E_OBLIGATION cannot drop ticket", None),
    "spend": ("5:48: E_BORROW left conflicts", "E0499"),
    "print": ("4:18: E_AUTHORITY par cannot transfer capabilities", None),
}


def verdict(cmd, diagnostic=None, output=""):
    p = subprocess.run(cmd, text=True, capture_output=True, timeout=40)
    if diagnostic:
        ok = p.returncode > 0 and not p.stdout and diagnostic in p.stderr
    else:
        ok = p.returncode == 0 and p.stdout == output
    if not ok:
        raise SystemExit(f"expected {diagnostic or 'success'} from {cmd}\n"
                         f"exit {p.returncode} stdout {p.stdout!r}\n{p.stderr[:1500]}")


def check_contracts(compiler, flags, engine, temp):
    for name, (diagnostic, rust_code) in CASES.items():
        for bad in (True, False):
            suffix = "" if bad else "_ok"
            path = CONTRACTS / f"{name}{suffix}.vva"
            expected = "price\n" if name == "print" else ""
            grants = ["--grant", "out"] if name == "print" else []
            verdict([compiler, "run", path, *flags, "--engine", engine, *grants],
                    f"{path.name}:{diagnostic}" if bad else None, expected)
            args = []
            if name in ("spend", "print"):
                path = CONTRACTS / f"{name}.rs"
                if bad:
                    args = ["--cfg", "bad"]
            elif name == "early":
                source = path.read_text().replace("linear struct", "struct")
                path = temp / "early.rs"
                path.write_text(source)
            binary = temp / "witness"
            refusal = rust_code if bad else None
            verdict(["rustc", "--edition=2021", "-Awarnings", path, *args, "-o", binary],
                    refusal)
            if not refusal:
                verdict([binary], output=expected)
        print(f"PASS {engine} {name} refusal and twin, Rust {rust_code or 'accepts both'}",
              flush=True)
