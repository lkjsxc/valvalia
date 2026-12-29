"""Run each valid twin, then check the primary diagnostic of its mistake."""
from pathlib import Path
import subprocess

CASES = {
    "darks": ("4:13", "E_TYPE", "array lengths", "4:20", "E0308"),
    "row": ("1:1", "E_BORROW", "copy conflicts", "3:5", "E0515"),
    "iterator": ("7:10", "E_BORROW", "reference conflicts", "7:10", "E0505"),
    "bin": ("9:13", "E_BORROW", "exclusive borrow held by a", "9:13", "E0499"),
    "band": ("6:13", "E_MOVE", "uninitialized or moved", "6:13", "E0382"),
    "shared": ("3:5", "E_BORROW", "immutable place", "3:5", "E0594"),
}


def invoke(cmd, good, marker="", reason=""):
    p = subprocess.run(cmd, capture_output=True, timeout=60)
    if good:
        assert p.returncode == 0 and not p.stdout, (cmd, p.stdout, p.stderr)
        return
    assert p.returncode == 1 and not p.stdout, (cmd, p.returncode, p.stdout)
    diagnostic = p.stderr.decode().splitlines()[0]
    assert marker in diagnostic and reason in diagnostic, (cmd, diagnostic)


def rust_source(path, source):
    # Only the scoped launcher and join syntax differ in Rust.
    if path.name.startswith("shared."):
        old = "let (job, local) = std::task::spawn(|| worker(input), || input[1]);"
        new = ("let (job, local) = std::thread::scope(|s| { "
               "let j = s.spawn(|| worker(input)); let v = input[1]; (j.join(), v) });")
        assert source.count(old) == 1 and source.count("job.join()") == 1
        return source.replace(old, new).replace("job.join()", "job.unwrap()")
    return source


def check(engine, compiler, flags, work):
    directory = Path(__file__).resolve().parent / "mistakes"
    for name, (location, code, why, site, rust_code) in CASES.items():
        for good in (True, False):
            path = directory / (name + (".ok.vva" if good else ".vva"))
            invoke([compiler, "run", path, *flags, "--engine", engine], good,
                   f"{path.name}:{location}: {code} ", why)
            witness, exe = work/"mistake.rs", work/"mistake"
            witness.write_text(rust_source(path, path.read_text()))
            invoke(["rustc", "-Awarnings", "--edition=2021", "--error-format=short",
                    witness, "-o", exe], good, f"mistake.rs:{site}: error[{rust_code}]")
            if good:
                invoke([exe], True)
        print(f"{name} twin ran, refused {location} {code}, Rust {site} {rust_code}")
    print(f"{engine} and Rust complete {len(CASES)}/6 pairs")
