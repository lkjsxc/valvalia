"""Exercise good versions before changing one loan, move or worker."""
from pathlib import Path
import re
import subprocess

SITES = {
    "local": "2:1: E_BORROW copy",
    "free": "5:13: E_BORROW mail",
    "edit": "6:5: E_BORROW mail",
    "send": "5:13: E_MOVE batch",
    "workers": "6:39: E_BORROW left",
    "stdout": "4:5: E_AUTHORITY par",
}

CASES = [
    ("local", "&source[..]", "&copy[..]", b"2\n", "E0515"),
    ("free", "release(mail.clone())", "release(mail)", b"1\n", "E0505"),
    ("edit", "scratch[0]", "mail[0]", b"81\n", "E0502"),
    ("send", "send(batch.clone())", "send(batch)", b"6\n", "E0382"),
    ("workers", "advance(&mut right)", "advance(&mut left)", b"4\n", "E0499"),
    ("stdout", "work(), work()", "work(), emit(&mut out)", b"x", None),
]


def rust_case(text):
    # Rust's scoped calls borrow the two decoders until the same join.
    text = text.replace("pub fn main()", "fn value()")
    text = re.sub(r"par \{ (advance\(.*?\)), (advance\(.*?\)) \};",
                  r"std::thread::scope(|s| { s.spawn(|| \1); s.spawn(|| \2); });", text)
    return text + 'fn main() { println!("{}", value()); }\n'


def check(compiler, flags, engine, dest):
    fixtures = Path(__file__).resolve().parent / "fixtures/mistakes"
    for name, old, new, expected, rust_error in CASES:
        passing = (fixtures / (name + ".vva")).read_text()
        assert passing.count(old) == 1
        broken = passing.replace(old, new)
        for bad, text in [(False, passing), (True, broken)]:
            src = dest / (name + ".vva")
            src.write_text(text)
            if bad:
                result = invoke([compiler, "check", src, *flags])
                diagnostic = f"{src.name}:{SITES[name]}"
                assert result.returncode == 1 and diagnostic in result.stderr.decode(), result
            else:
                grants = ["--grant", "out", "--grant", "threads=2"] if name == "stdout" else []
                result = invoke([compiler, "run", src, *flags, "--engine", engine, *grants])
                assert result.returncode == 0 and result.stdout == expected, result
            if rust_error:
                src = src.with_suffix(".rs")
                src.write_text(rust_case(text))
                binary = dest / "rust-case"
                result = invoke(["rustc", "--edition=2021", "-Awarnings", src, "-o", binary])
                if bad:
                    assert result.returncode == 1 and rust_error in result.stderr.decode(), result
                else:
                    assert result.returncode == 0 and invoke([binary]).stdout == expected, result
        print("PAIR", name, expected, SITES[name], rust_error or "valvalia only", flush=True)
    print("MISTAKES", len(CASES), "pairs complete")


def invoke(argv):
    return subprocess.run(argv, capture_output=True, timeout=12)
