"""The same ten source files go to both compilers."""
from pathlib import Path
import subprocess


def check(compiler, root):
    fixtures = Path(__file__).parent / "fixtures/loans"
    for name, rust_error in [("growth", "E0502"), ("local", "E0515"),
                             ("aliases", "E0499"), ("moved", "E0382"),
                             ("chunk", "E0597")]:
        vva_error = "E_MOVE" if name == "moved" else "E_BORROW"
        for good in (False, True):
            src = fixtures / (name + ("_ok" if good else "") + ".vva")
            for cmd, code in [
                    ([compiler, "check", src], vva_error),
                    (["rustc", "--edition=2021", "--emit=metadata", "-o",
                      root / "control.rmeta", src], rust_error)]:
                result = subprocess.run(cmd, capture_output=True, timeout=40)
                message = (result.stdout + result.stderr).decode()
                if good:
                    assert result.returncode == 0, (src, message)
                else:
                    assert result.returncode == 1 and code in message, (src, message)
        print("LOANS", name, vva_error, rust_error, "twins accepted", flush=True)
