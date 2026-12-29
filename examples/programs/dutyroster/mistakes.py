"""Each source starts with a working use of the same language feature."""
from pathlib import Path
import subprocess


# name, passing program, replacement, valvalia diagnostic, Rust diagnostic
CASES = [
    ("local", """fn name<'a>(names: &'a Vec<String>) -> &'a str {
    let local = vec![String::from("lost")];
    names[0].as_str()
}
pub fn main() -> usize {
    let names = vec![String::from("Ada")];
    name(&names).len()
}
""", ("names[0]", "local[0]"), "E_BORROW", "E0515"),
    ("grow", """pub fn main() -> usize {
    let mut names = vec![String::from("Ada")];
    let mut others: Vec<String> = Vec::new();
    let name = names[0].as_str();
    others.push(String::from("Ben"));
    name.len()
}
""", ("others.push", "names.push"), "E_BORROW", "E0502"),
    ("erase", """use std::collections::BTreeMap;
pub fn main() -> usize {
    let mut starts: BTreeMap<usize, usize> = BTreeMap::new();
    starts.insert(30, 3);
    let mut other: BTreeMap<usize, usize> = BTreeMap::new();
    let mut it = starts.range(0..60);
    other.remove(&30);
    let (_, value) = it.next().unwrap();
    *value
}
""", ("other.remove", "starts.remove"), "E_BORROW", "E0502"),
    ("moved", """struct Proposal { changes: Vec<usize> }
pub fn main() -> usize {
    let sent = Proposal { changes: vec![1usize, 2, 3] };
    let received = sent;
    received.changes.len()
}
""", ("received.changes", "sent.changes"), "E_MOVE", "E0382"),
    ("alias", """fn put(index: &mut Vec<usize>) -> usize {
    index.push(1);
    index.len()
}
pub fn main() -> usize {
    let mut a: Vec<usize> = vec![1];
    let mut b: Vec<usize> = Vec::new();
    let (x, y) = par { put(&mut a), put(&mut b) };
    x + y
}
""", ("put(&mut b)", "put(&mut a)"), "E_BORROW", "E0499"),
    ("stdout", """fn write(out: &mut Stdout) { out.write(b"inside"); }
fn silent() {}
fn count() -> usize { 3 }
pub fn main(mut out: Stdout) {
    let (_, n) = par { silent(), count() };
    out.write(format!("{n}\\n").as_bytes());
}
""", ("par { silent(),", "par { write(&mut out),"), "E_AUTHORITY", None),
]


def rust_source(source):
    source = source.replace("pub fn main()", "fn value()")
    source = source.replace("par { put(&mut a), put(&mut b) }", """std::thread::scope(|s| {
        let a1 = s.spawn(|| put(&mut a));
        let b1 = s.spawn(|| put(&mut b));
        (a1.join().unwrap(), b1.join().unwrap())
    })""")
    return source + 'fn main() { println!("{}", value()); }\n'


def attempt(cmd):
    return subprocess.run(cmd, capture_output=True, timeout=45)


SITES = {
    "local": "1:1: E_BORROW local conflicts with shared borrow",
    "grow": "5:5: E_BORROW names conflicts with shared borrow",
    "erase": "7:5: E_BORROW starts conflicts with shared borrow held by it.map",
    "moved": "5:5: E_MOVE sent.changes is uninitialized or moved",
    "alias": "8:41: E_BORROW a conflicts with exclusive borrow",
    "stdout": "5:18: E_AUTHORITY par cannot transfer capabilities",
}


def twins(engine, tmp, compiler, flags):
    for name, source, (old, new), code, rust_code in CASES:
        assert source.count(old) == 1
        for fails in (False, True):
            case = name + ("_bad" if fails else "_ok")
            example = Path(tmp) / (case + ".vva")
            example.write_text(source.replace(old, new) if fails else source)
            grants = ["--grant", "out"] if name == "stdout" else []
            result = attempt([compiler, "run", example, *flags, "--engine", engine, *grants])
            reason = result.stderr.decode()
            if fails:
                if (result.returncode == 0 or result.stdout or
                        not reason.startswith(f"{example}:{SITES[name]}")):
                    raise SystemExit(f"{case} expected {code}, got {result!r}")
                print(engine, case, reason.splitlines()[0], flush=True)
            elif result.returncode or result.stdout != b"3\n" or reason:
                raise SystemExit(f"passing {case} failed {result!r}")
            if rust_code:
                rs = example.with_suffix(".rs")
                witness = rust_source(source)
                rs.write_text(witness.replace(old, new) if fails else witness)
                binary = example.with_suffix("")
                rust = attempt(["rustc", "--edition=2021", "-Awarnings", rs, "-o", binary])
                if fails:
                    if rust.returncode == 0 or rust_code not in rust.stderr.decode():
                        raise SystemExit(f"Rust {case} expected {rust_code}, got {rust!r}")
                else:
                    if rust.returncode:
                        raise SystemExit(f"Rust {case} failed {rust!r}")
                    value = attempt([binary])
                    if value.returncode or value.stdout != b"3\n":
                        raise SystemExit(f"Rust {case} wrong value {value!r}")
        print(name, "PASS", rust_code or "valvalia authority only", flush=True)
