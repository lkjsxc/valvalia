"""Require the expected rejection on the offending line and run the twins."""
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent / "ownership"
CASES = {
    "table": (1, 1, "E_BORROW table conflicts", "E0515"),
    "queued": (7, 5, "E_BORROW names[$] conflicts", "E0502"),
    "caller": (4, 5, "E_BORROW name conflicts", "E0597"),
    "popped": (5, 13, "E_MOVE popped.*", "E0382"),
    "exclusive": (8, 53, "E_BORROW stack conflicts with exclusive", "E0499"),
    "join": (5, 13, "E_MOVE job is", "E0382"),
}


def rejection(cmd):
    result = subprocess.run(cmd, capture_output=True, timeout=40)
    if result.returncode != 1:
        raise ValueError(f"expected refusal, got {result.returncode} for {cmd}")
    return (result.stdout + result.stderr).decode()


def compare(compiler, flags, engine, tmp, run):
    adapter = (HERE / "adapter.rs").read_text()
    for suffix in ("_ok", ""):
        # Each module has its own main body and diagnostic. Joining them
        # saves loading the standard library for every single small case.
        bundle = ""
        checks = []
        for name, (row, col, message, rust) in CASES.items():
            source = (HERE / f"{name}{suffix}.vva").read_text()
            path = tmp / f"{name}{suffix}.rs"
            path.write_text(source.replace("use std::task;", "") +
                            (adapter if "use std::task;" in source else ""))
            exe = tmp / name
            cmd = ["rustc", "--edition=2021", path, "-o", exe]
            if suffix:
                run(cmd)
                run([exe])
            else:
                diagnostic = rejection(cmd)
                if f"error[{rust}]" not in diagnostic:
                    raise ValueError(diagnostic)
            bundle += f"mod {name} {{\n"
            checks.append(f":{bundle.count(chr(10)) + row}:{col}: {message}")
            bundle += source.replace("pub fn main()", "pub fn run()") + "}\n"
        bundle += "pub fn main() {\n" + "".join(f"    {name}::run();\n" for name in CASES) + "}\n"
        group = tmp / f"loans{suffix}.vva"
        group.write_text(bundle)
        cmd = [compiler, "run", group, *flags, "--engine", engine]
        if suffix:
            run(cmd)
        else:
            diagnostic = rejection(cmd)
            for check in checks:
                if str(group) + check not in diagnostic:
                    raise ValueError((check, diagnostic))
    print(f"ownership {engine} and Rust 6/6 refusals and 6/6 passing twins")
