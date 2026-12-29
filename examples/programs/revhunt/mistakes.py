"""Bind every refusal to its site, with a runnable twin on each route."""
from pathlib import Path
import subprocess

CASES = {
    "local": ("1:1", "E_BORROW local conflicts", "E0515", 3),
    "grow": ("5:5", "E_BORROW history conflicts", "E0502", 5),
    "temporary": ("4:1", "E_BORROW a temporary value conflicts", "E0716", 4),
    "batch": ("6:28", "E_MOVE b is uninitialized or moved", "E0382", 6),
    "ticket": ("6:59", "E_MOVE a is uninitialized or moved", "E0382", 6),
    "join": ("4:21", "E_MOVE job is uninitialized or moved", "E0382", 4),
}


def refused(command, expected, cause):
    result = subprocess.run(command, capture_output=True, text=True, timeout=30)
    first = result.stderr.splitlines()[0] if result.stderr else ""
    if (result.returncode <= 0 or result.stdout or expected not in first
            or cause not in result.stderr):
        raise ValueError(f"expected {expected} {cause}, status {result.returncode} "
                         f"stdout={result.stdout[:100]} stderr={result.stderr[:500]}")


def check(engine, run, compiler, flags, work):
    root = Path(__file__).with_name("mistakes")
    scoped = (root / "scoped.rs").read_text()
    done = 0
    for name, (site, diagnostic, rust_code, rust_line) in CASES.items():
        for suffix in ["_ok", ""]:
            path = root / f"{name}{suffix}.vva"
            valvalia = [compiler, "run", path, *flags, "--engine", engine]
            source = work / f"{name}{suffix}.rs"
            body = path.read_text()
            if "std::task::spawn" in body:
                body = body.replace("std::task::spawn", "spawn") + "\n" + scoped
            source.write_text(body)
            exe = work / "control"
            rust = ["rustc", "--edition=2021", "-Awarnings", source, "-o", exe]
            if suffix:
                run(rust)
                if run([exe]) or run(valvalia):
                    raise ValueError(f"{name} unexpected output")
            else:
                refused(rust, f"error[{rust_code}]", f"{name}.rs:{rust_line}:")
                refused(valvalia, f"{name}.vva:{site}: {diagnostic}", diagnostic)
            done += 1
        print(f"{name} twin passed, refusal {site} {diagnostic} / {rust_code}", flush=True)
    if not done or done != len(CASES)*2:
        raise ValueError("missing ownership case")
    return done
