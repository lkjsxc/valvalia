"""Reject a single ownership mistake relative to each passing source."""
from pathlib import Path
import subprocess

CASES = Path(__file__).resolve().parent / "fixtures/ownership"
CHANGES = {
    "undo": ("assert_eq!(first, 1);", "assert_eq!(first, ticket.undo());"),
    "cutoff": ("return token.restore();", "return 7;"),
    "iter": ("let mut iter = moves(&cells);",
             "let mut iter = moves(&cells);\n    play(&mut cells);"),
    "arms": ("store(&mut t.b)", "store(&mut t.a)"),
    "line": ("assert_eq!(n, 5);", "assert_eq!(n, line.path.len());"),
}


def make_pair(name):
    good = (CASES / f"{name}.vva").read_text()
    old, new = CHANGES[name]
    assert good.count(old) == 1
    return good, good.replace(old, new)


def rust_source(source):
    # Rust's ordinary value may be discarded. A second move is forbidden.
    source = source.replace("linear struct", "struct")
    if "par {" in source:
        end = "b" if "store(&mut t.b)" in source else "a"
        line = next(s for s in source.splitlines() if "par {" in s)
        source = source.replace(line, """
    let (a,b) = std::thread::scope(|scope| {
        let first = scope.spawn(|| store(&mut t.a));
        let second = scope.spawn(|| store(&mut t.""" + end + """));
        (first.join().unwrap(), second.join().unwrap())
    });""")
    return source


EXPECTED = {
    "undo": ("12:23: E_MOVE ticket", "E0382"),
    "cutoff": ("12:9: E_OBLIGATION cannot drop token", None),
    "iter": ("8:10: E_BORROW cells", "E0502"),
    "arms": ("8:46: E_BORROW t.a", "E0499"),
    "line": ("6:19: E_MOVE line.path", "E0382"),
}


def verdict(cmd, reason):
    run = subprocess.run(cmd, timeout=45, text=True, capture_output=True)
    if reason is None:
        assert run.returncode == 0, run.stderr
    else:
        assert run.returncode > 0 and reason in run.stderr, (cmd, run.stderr[:1000])


def check(work, compiler, engine, rust, run):
    library = ["--no-store", "--library-dir", compiler.parent / "library"]
    twins = work / "twins"
    twins.mkdir()
    for name, (reason, code) in EXPECTED.items():
        good, bad = make_pair(name)
        (twins / f"{name}.vva").write_text(good)
        (twins / f"{name}.rs").write_text(rust_source(good))
        broken = work / f"{name}_bad.vva"
        broken.write_text(bad)
        verdict([compiler, "check", broken, *library], reason)
        shared = broken.with_suffix(".rs")
        shared.write_text(rust_source(bad))
        verdict([rust, "--edition=2021", "--emit=metadata", shared, "-o", work / "bad.rmeta"],
                f"error[{code}]" if code else None)
        print(name, reason, "Rust", code or "accepted")
    source = "".join(f"mod {name};\n" for name in EXPECTED)
    source += "pub fn main() {\n" + "".join(f"    {name}::main();\n" for name in EXPECTED) + "}\n"
    (twins / "main.vva").write_text(source)
    (twins / "main.rs").write_text(source)
    run([compiler, "run", twins / "main.vva", *library, "--engine", engine])
    run([rust, "--edition=2021", twins / "main.rs", "-o", twins / "pass"])
    run([twins / "pass"])
    print("5 ownership pairs complete")
