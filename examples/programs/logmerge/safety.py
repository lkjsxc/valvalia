"""Bind refusals to the offending operation and execute a near twin."""
import subprocess as sp


# name, source site and diagnostic fragment, Rust diagnostic, twin stdout
PAIRS = [
    ("local", "1:1: E_BORROW line conflicts with shared borrow", "E0515", b"97\n"),
    ("carry", "4:5: E_BORROW carry conflicts with shared borrow", "E0502", b"7\n"),
    ("heap", "6:5: E_BORROW heap conflicts with exclusive borrow", "E0499", b"7\n"),
    ("batch", "5:5: E_MOVE batch[$] is uninitialized or moved", "E0382", b"10\n"),
    ("queue", "8:25: E_BORROW queue conflicts with exclusive borrow", "E0499", b"7\n"),
    ("output", "4:5: E_AUTHORITY par cannot transfer capabilities", None, b"step\n"),
]


def reject(command, wanted):
    result = sp.run(command, capture_output=True, timeout=40)
    assert result.returncode == 1 and wanted in result.stderr.decode(), (
        command, wanted, result.returncode, result.stderr[:500])


def shared(source, target):
    program = source.read_text().replace("fn main()", "fn probe()")
    target.write_text(program + '\nfn main() { println!("{}", probe()); }\n')


def check(engine, compiler, flags, here, target, run):
    for name, site, rust_code, expected in PAIRS:
        bad = here / "safety" / f"{name}-bad.vva"
        good = bad.with_name(f"{name}-good.vva")
        reject([compiler, "check", bad, *flags], f"{bad.name}:{site}")
        grants = [] if rust_code else ["--grant", "out"]
        actual = run([compiler, "run", good, *flags, "--engine", engine, *grants])
        assert actual == expected, (name, actual)
        if rust_code:
            path = target / f"safe_{name}.rs"
            exe = path.with_suffix("")
            command = ["rustc", "--edition=2021", path, "-o", exe]
            shared(bad, path)
            reject(command, f"error[{rust_code}]")
            shared(good, path)
            run(command)
            assert run([exe]) == expected
        print(engine, name, site, rust_code or "valvalia-only", "twin", actual.strip())
    print(engine, "safety 6/6 and Rust 5/5 complete")
