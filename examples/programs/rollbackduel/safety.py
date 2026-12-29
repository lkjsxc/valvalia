"""Run the six small mistakes and their nearest passing source variants."""
from pathlib import Path
import subprocess

CASES = {
    "overwrite": ("let view = &saved[0];\n    saved[0] = 7;",
                  "saved[0] = 3;\n    let view = &saved[0];", "E0502"),
    "local": ("&replay[0]", "base", "E0515"),
    "twice": ("score + ticket.publish()", "score", "E0382"),
    "early": ("return 0;", "return ticket.cancel();", None),
    "sent": ("accepted + reply[0]", "accepted", "E0382"),
    "shared": ("play(&mut a) }", "play(&mut b) }", "E0499"),
}


SITES = {
    "overwrite": "4:5: E_BORROW saved",
    "local": "1:1: E_BORROW replay",
    "twice": "9:13: E_MOVE ticket",
    "early": "8:16: E_OBLIGATION cannot drop ticket",
    "sent": "5:16: E_MOVE reply",
    "shared": "8:43: E_BORROW a conflicts",
}


def rust_source(body):
    # The expression in par becomes two sibling scoped closures.
    body = body.replace("linear struct", "struct")
    if "par {" in body:
        arm = "a" if "play(&mut a) }" in body else "b"
        body = body.replace("par { play(&mut a), play(&mut " + arm + ") }",
                            """std::thread::scope(|s| {
        let left = s.spawn(|| play(&mut a));
        let right = s.spawn(|| play(&mut """ + arm + """));
        (left.join().unwrap(), right.join().unwrap())
    })""")
    return body + '\nfn main() { println!("{}", probe()); }\n'


def check(run, compare, compiler, flags, engine, work):
    root = Path(__file__).resolve().parent / "fixtures" / "safety"
    for name, (bad, good, rust_error) in CASES.items():
        file = root / (name + ".vva")
        body = file.read_text()
        assert body.count(bad) == 1
        twin = body.replace(bad, good)
        ok = work / (name + "_ok.vva")
        ok.write_text(twin)
        args = [compiler, "run", file, *flags, "--engine", engine]
        failure = subprocess.run(args, capture_output=True, text=True, timeout=30)
        expected = f"{name}.vva:{SITES[name]}"
        if failure.returncode != 1 or failure.stdout or expected not in failure.stderr:
            raise SystemExit(f"wrong refusal for {expected}\n{failure.stderr}")
        print(expected, rust_error or "Rust permits drop", flush=True)
        args[2] = ok
        compare(name + " twin", run(args), "3\n")
        rs = work / (name + ".rs")
        binary = work / name
        compile_rs = ["rustc", "--edition", "2021", "-Awarnings", rs, "-o", binary]
        rs.write_text(rust_source(body))
        p = subprocess.run(compile_rs, capture_output=True, text=True, timeout=30)
        if rust_error:
            assert p.returncode and rust_error in p.stderr, (name, p.stderr)
        else:
            assert p.returncode == 0
            compare("Rust allows implicit drop", run([binary]), "0\n")
        rs.write_text(rust_source(twin))
        run(compile_rs)
        compare(name + " Rust twin", run([binary]), "3\n")
    print(f"{engine} complete 6/6 located refusals and 6/6 twins, Rust 5 refusals and 7 values")
