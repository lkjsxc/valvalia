"""Compile the actual misuse and the nearest successful form."""
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent / "controls"
CASES = [
    ("dump", "6", "4:10: E_BORROW dump conflicts", "E0505"),
    ("slot", "7", "4:5: E_BORROW slots", "E0502"),
    ("counter", "3", "9:23: E_BORROW live conflicts", "E0499"),
    ("proposal", "2", "5:20: E_MOVE batch", "E0382"),
    ("workers", "2", "5:5: E_TRAIT", "E0594"),
    ("output", "5", "7:18: E_AUTHORITY par cannot transfer capabilities", None),
]

# Rust's scoped threads receive the same shared Fn visitor. Stdout
# authority belongs to valvalia alone and has no Rust twin.
SCOPED = """
fn par_for_each<F: Fn(usize, &mut usize) + Sync>(items: &mut [usize], visit: F) {
    std::thread::scope(|scope| {
        for (i, item) in items.iter_mut().enumerate() {
            let f = &visit;
            scope.spawn(move || f(i, item));
        }
    });
}
"""


def rust(build, path, value, code):
    text = path.read_text().replace("pub fn main()", "fn example()")
    text = text.replace("use std::slice::par_for_each;", SCOPED)
    text += f"\nfn main() {{ assert_eq!(example(), {value}); }}\n"
    source = build / "twin.rs"
    source.write_text(text)
    exe = build / "twin"
    result = subprocess.run(["rustc", "--edition=2021", source, "-o", exe],
                            capture_output=True, timeout=15)
    if code:
        if result.returncode == 0 or f"error[{code}]" not in result.stderr.decode():
            raise AssertionError((path, code, result.stderr))
    else:
        result.check_returncode()
        subprocess.run([exe], check=True, timeout=5)


def check(compiler, flags, engine, build):
    for name, value, diag, rust_code in CASES:
        for bad in (True, False):
            path = ROOT / (name + ("_bad" if bad else "") + ".vva")
            grants = ["--grant", "out"] if name == "output" else []
            command = [compiler, "run", path, *flags, "--engine", engine, *grants]
            result = subprocess.run(command, capture_output=True, timeout=20)
            if bad:
                want = f"{path.name}:{diag}"
                first = result.stderr.decode().splitlines()
                if not result.returncode or result.stdout or not first or want not in first[0]:
                    raise AssertionError((command, want, result.stdout, first))
                if name == "workers" and "Fn signature" not in first[0]:
                    raise AssertionError(first[0])
            elif result.returncode or result.stderr or result.stdout != (value + "\n").encode():
                raise AssertionError((command, result.returncode, result.stdout, result.stderr))
            if rust_code:
                rust(build, path, value, rust_code if bad else None)
        print("control", engine, name, diag, rust_code or "valvalia only", flush=True)
    print("complete 6/6 valvalia pairs, 5/5 Rust pairs")
