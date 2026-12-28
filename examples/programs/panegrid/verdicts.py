"""Check the same ownership pairs with both compilers."""
import os
import subprocess

CASES = {
    "grow": ("E0502", "E_BORROW"),
    "alias": ("E0499", "E_BORROW"),
    "retain": ("E0597", "E_BORROW"),
    "local": ("E0515", "E_BORROW"),
    "history": ("E0382", "E_MOVE"),
}

def compare(here, work):
    for name, (rust, vva) in CASES.items():
        for ok in [True, False]:
            src = here/"fixtures/loans"/(name + ("_ok" if ok else "") + ".vva")
            for command, code in [
                (["rustc", "--edition=2021", "--emit=metadata", src, "-o", work/"test.rmeta"], rust),
                ([os.environ["VALVALIA_COMPILER"], "check", src], vva)
            ]:
                p = subprocess.run(command, capture_output=True, text=True, timeout=20)
                if (p.returncode == 0) != ok or (not ok and code not in p.stderr):
                    raise AssertionError((src.name, code, p.returncode, p.stderr[:800]))
    print("ownership complete", len(CASES), "pairs")
