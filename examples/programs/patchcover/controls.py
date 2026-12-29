"""One change per failed program. Rust shares the first four bodies."""
import os
from pathlib import Path
import re
import subprocess

# Each (bad, good) pair changes just the indicated expression or statement.
# Rust's edition 2021 is sufficient here. All views are used after the change.
SHARED = [
    ("discard", "E_BORROW", "E0597", """pub fn main() {
    let path;
    {
        let block = String::from("SF:src");
        path = &block[3..];
    }
    assert!(path.len() == 3);
}
""", "&block[3..]", "block[3..].to_string()"),
    ("manifest", "E_BORROW", "E0502", """pub fn main() {
    let mut text = String::from("job A test");
    let label = &text[6..];
    text.clear();
    assert!(label.len() == 4);
}
""", "&text[6..]", "text[6..].to_string()"),
    ("pending", "E_BORROW", "E0502", """struct Row { path: String }
pub fn main() {
    let mut pending = vec![Row { path: String::from("f") }];
    let path = pending[0].path.as_str();
    pending.clear();
    assert!(path.len() == 1);
}
""", "pending[0].path.as_str()", "pending[0].path.clone()"),
    ("send", "E_MOVE", "E0382", """struct Report { rows: Vec<usize> }
fn send(report: Report) { assert!(report.rows.len() == 1); }
pub fn main() {
    let report = Report { rows: vec![1usize] };
    send(report);
    send(report);
}
""", "    send(report);\n    send(report);", "    send(report);"),
]

PARALLEL = [
    ("index", "E_BORROW", "E0499", """fn worker(n: &mut usize) { *n += 1; }
pub fn main() {
    let mut index = 0usize;
    let mut other = 0usize;
    par { worker(&mut index), worker(&mut index) };
}
""", ", worker(&mut index)", ", worker(&mut other)"),
    ("stdout", "E_AUTHORITY", None, """fn write(out: &mut Stdout) { out.write(b"ok"); }
fn parse() {}
pub fn main(mut out: Stdout) {
    par { write(&mut out), parse() };
}
""", "par { write(&mut out), parse() };", "par { parse(), parse() };\n    write(&mut out);"),
]


def scoped(s):
    return re.sub(r"par \{ (.*?), (.*?) \};",
                  r"std::thread::scope(|s| { s.spawn(|| \1); s.spawn(|| \2); });", s)


def check(root, engine):
    v = Path(os.environ["VALVALIA_COMPILER"])
    shared = 0
    locations = {"discard": "3:5", "manifest": "4:5", "pending": "5:5",
                 "send": "6:10", "index": "5:38", "stdout": "4:5"}
    for name, code, rust_code, bad, old, replacement in SHARED + PARALLEL:
        assert bad.count(old) == 1
        for accept, src in [(False, bad), (True, bad.replace(old, replacement))]:
            path = root / (name + ("_ok" if accept else "") + ".vva")
            path.write_text(src)
            args = [v, "run", path, "--no-store", "--library-dir", v.parent / "library",
                    "--engine", engine]
            if name == "stdout":
                args += ["--grant", "out"]
            p = subprocess.run(args, capture_output=True, timeout=40)
            err = p.stderr.decode()
            if accept:
                assert p.returncode == 0 and p.stdout == (b"ok" if name == "stdout" else b""), err
            else:
                assert p.returncode and not p.stdout and f"{name}.vva:{locations[name]}: {code} " in err, (name, err)
                print(name, err.splitlines()[0].split("/")[-1], flush=True)
            if rust_code:
                path.write_text(scoped(src))
                r = subprocess.run(["rustc", "--edition=2021", "--emit", "metadata",
                                    "-Awarnings", path, "-o", root / "control.rmeta"],
                                   capture_output=True, timeout=20)
                assert (r.returncode == 0) == accept, (name, r.stderr)
                if not accept:
                    assert rust_code in r.stderr.decode(), r.stderr
                    shared += 1
    print(engine, "six rejections and six passing twins,", shared, "Rust pairs", flush=True)
