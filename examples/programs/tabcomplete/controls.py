"""Check each ownership error at its own source site and execute all legal twins."""
import subprocess
import sys


CASES = [
    ("local", "1:1: E_BORROW word conflicts", "E0515", 2),
    ("line", "4:5: E_BORROW line conflicts", "E0502", 4),
    ("query", "4:5: E_BORROW q conflicts", "E0597", 2),
    ("index", "5:5: E_BORROW index conflicts", "E0506", 3),
    ("page", "5:18: E_MOVE page is uninitialized or moved", "E0382", 14),
    ("cancel", "4:9: E_OBLIGATION cannot drop worker", None, 9),
]


def rejected(command, site):
    run = subprocess.run(command, capture_output=True, timeout=30)
    errors = run.stderr.decode()
    assert run.returncode > 0 and not run.stdout, (command, run.returncode, run.stdout)
    assert site in errors.splitlines()[0], (site, errors)
    return errors.splitlines()[0]


def verify(api, engine):
    folder = api.HERE / "fixtures"
    positives, rust = [], []
    for name, site, code, result in CASES:
        path = folder / f"{name}.vva"
        cmd = [api.COMPILER, "run", path, *api.LIB, "--engine", engine]
        first = rejected(cmd, f"{name}.vva:{site}")
        print(first.split("fixtures/")[-1])
        source = (folder / f"{name}_ok.vva").read_text()
        positives.append(source.replace("fn main()", f"fn ok_{name}()"))
        if code:
            # Use the identical body and adapt only the entry return convention.
            rs = api.TMP / f"bad_{name}.rs"
            rs.write_text(path.read_text().replace("fn main()", "fn specimen()") +
                          "\nfn main() { let _ = specimen(); }\n")
            rejected(["rustc", "--edition=2021", rs, "-o", api.TMP / "bad"], f"error[{code}]")
            rust.append(positives[-1])
    # One invocation for passing twins. Print every value separately so a
    # mistake in one cannot compensate for a second, different mistake.
    twins = api.TMP / "twins.vva"
    body = "".join(f'out.write(format!("{{}}\\n", ok_{name}()).as_bytes());\n'
                   for name, *_ in CASES)
    twins.write_text("\n".join(positives) + "fn main(mut out: Stdout) {\n" + body + "}\n")
    run = [api.COMPILER, "run", twins, *api.LIB, "--engine", engine, "--grant", "out"]
    expected = "".join(f"{value}\n" for *_, value in CASES)
    api.compare("passing twins", api.execute(run), expected.encode())
    peer = api.TMP / "twins.rs"
    body = "".join(f'println!("{{}}", ok_{name}());\n' for name, _, code, _ in CASES if code)
    peer.write_text("\n".join(rust) + "fn main() {\n" + body + "}\n")
    binary = api.TMP / "twins-rust"
    api.execute(["rustc", "--edition=2021", peer, "-o", binary])
    common = "".join(f"{v}\n" for _, _, code, v in CASES if code)
    api.compare("Rust twins", api.execute([binary]), common.encode())
    print(f"complete {engine} 6/6 refusals, 6/6 twins, Rust 5/5 shared pairs")


if __name__ == "__main__":
    import check
    check.TMP.mkdir(parents=True, exist_ok=True)
    verify(check, sys.argv[1])
