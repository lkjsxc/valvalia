"""One change per ownership control. Rust keeps the same storage and uses a scope."""
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent / "ownership"

# Passing source, edit, expected Rust diagnostic.
CASES = {
    "private": ("meter.add();", "meter.balance = 1;", "E0616"),
    "local": ("&mut owner.queue", "&mut local.queue", "E0515"),
    "cancel": ("assert!(*head == 4);\n    p.cancel();",
               "p.cancel();\n    assert!(*head == 4);", "E0502"),
    "moved": ("spend(second)", "spend(first)", "E0382"),
    "workers": ("refill(&mut b)", "refill(&mut a)", "E0499"),
    "shared": ("advance(link: &mut Link)", "advance(link: &Link)", "E0594"),
}


def twin(name):
    good = (HERE / (name + ".vva")).read_text()
    old, new, _ = CASES[name]
    assert good.count(old) == 1
    return good, good.replace(old, new)


def rust(text):
    text = text.replace("pub sealed struct", "pub struct")
    if "par {" in text:
        text = text.replace("par { refill(&mut a), refill(",
                            "std::thread::scope(|s| { let task = s.spawn(|| refill(&mut a)); let v = refill(")
        text = text.replace(") };\n    assert!(x", "); (task.join().unwrap(), v) });\n    assert!(x")
    return text


SITES = {
    "private": "11:5: E_PRIVACY field credit::Meter::balance is private",
    "local": "2:1: E_BORROW local conflicts with exclusive borrow held by $ (created at 4:5)",
    "cancel": "8:5: E_BORROW p conflicts with shared borrow held by head",
    "moved": "7:28: E_MOVE first is uninitialized or moved",
    "workers": "9:47: E_BORROW a conflicts with exclusive borrow held by $ (created at 9:31)",
    "shared": "3:5: E_BORROW assignment through an immutable place",
}


def refused(cmd, prefix):
    proc = subprocess.run(cmd, capture_output=True, timeout=45)
    diag = proc.stderr.decode()
    assert proc.returncode == 1 and not proc.stdout, (cmd, proc.returncode, diag)
    assert diag.startswith(prefix), (prefix, diag)


def verify(engine, work, compiler, flags, run):
    assert set(CASES) == set(SITES) and len(CASES) == 6
    for name, (_, _, rust_error) in CASES.items():
        good, bad = twin(name)
        binary = work / name
        rs = work / f"{name}.rs"
        vva = work / f"{name}.vva"
        rustc = ["rustc", "--edition=2021", "-Awarnings", rs, "-o", binary]
        valvalia = [compiler, "run", vva, *flags, "--engine", engine]
        vva.write_text(good)
        rs.write_text(rust(good))
        assert not run(rustc)
        assert not run([binary])
        assert not run(valvalia)
        vva.write_text(bad)
        rs.write_text(rust(bad))
        refused(rustc, f"error[{rust_error}]")
        refused(valvalia, f"{vva}:{SITES[name]}")
        print(engine, "twin passed,", name, "rejected", SITES[name], rust_error)
    print("ownership", engine, "6/6 twins and 6/6 refusals including Rust")
