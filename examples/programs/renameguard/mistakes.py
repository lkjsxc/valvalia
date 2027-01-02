"""Near-identical ownership controls. All passing cases must produce three."""
from pathlib import Path
import os
import subprocess
import tempfile

SITES = {
    "discard": "3:5: E_BORROW text conflicts with shared borrow held by name",
    "mutate": "5:5: E_BORROW data[$] conflicts with shared borrow held by scope.name",
    "child": "5:5: E_BORROW index conflicts with shared borrow held by child",
    "overlap": "3:45: E_BORROW edits conflicts with exclusive borrow held by left",
    "twice": "5:17: E_MOVE edits is uninitialized or moved",
    "join": "1:1: E_OBLIGATION cannot drop worker",
}

# Each variant changes only the marked line(s).
CASES = {
    "discard": ("""
fn main() -> usize {
    let name;
    {
        let text = "abc".to_string();
        name = SELECT;
    }
    name.len()
}""", "text[..].to_string()", "&text[..]", "E_BORROW", "E0597"),
    "mutate": ("""
struct Scope<'a> { name: &'a [u8] }
fn main() -> usize {
    let mut data = vec![1u8, 2, 3];
    let scope = Scope { name: &data[..] };
    SELECT
    n
}""", "let n = scope.name.len(); data[0] = 9;",
        "data[0] = 9; let n = scope.name.len();", "E_BORROW", "E0502"),
    "child": ("""
struct Scope { children: Vec<usize> }
fn main() -> usize {
    let mut index = vec![Scope { children: vec![3usize] }];
    let child = &index[0].children[0];
    SELECT
    n
}""", "let n = *child; index.pop();",
        "index.pop(); let n = *child;", "E_BORROW", "E0502"),
    "overlap": ("""
fn main() -> usize {
    let mut edits = vec![0usize, 0, 0];
    SELECT
    left[1] = 1;
    right[0] = 2;
    left[1] + right[0]
}""", "let (left, right) = edits.split_at_mut(2);",
        "let left = &mut edits[..2]; let right = &mut edits[1..];", "E_BORROW", "E0499"),
    "twice": ("""
fn send(edits: Vec<usize>) -> usize { edits.len() }
fn main() -> usize {
    let edits = vec![1usize, 2];
    let sent = send(edits);
    sent + send(SELECT)
}""", "vec![3usize]", "edits", "E_MOVE", "E0382"),
    "join": ("""
fn main() -> usize {
    let (worker, local) = std::task::spawn(|| 2usize, || 1usize);
    SELECT
}""", "worker.join() + local", "2 + local", "E_OBLIGATION", None),
}


def source(case, good, rust=False):
    template, twin, mistake, _, _ = CASES[case]
    code = template.strip().replace("SELECT", twin if good else mistake) + "\n"
    if rust:
        if case == "join":
            code = """fn main() -> usize {
    std::thread::scope(|s| {
        let worker = s.spawn(|| 2usize);
        let local = 1usize;
        SELECT
    })
}
""".replace("SELECT", "worker.join().unwrap() + local" if good else "2 + local")
        code = code.replace("fn main()", "fn probe()")
        code += 'fn main() { println!("{}", probe()); }\n'
    return code


def check_case(engine, case, good):
    rust = engine == "rust"
    expectation = CASES[case][4 if rust else 3] if not good else None
    with tempfile.TemporaryDirectory(dir="target") as tmp:
        src = Path(tmp) / (case + (".rs" if rust else ".vva"))
        src.write_text(source(case, good, rust))
        if rust:
            exe = Path(tmp) / "control"
            cmd = ["rustc", "--edition", "2021", "-Awarnings", str(src), "-o", str(exe)]
        else:
            cc = Path(os.environ["VALVALIA_COMPILER"])
            cmd = [str(cc), "run", str(src), "--engine", engine,
                   "--no-store", "--library-dir", str(cc.parent / "library")]
        run = subprocess.run(cmd, capture_output=True, text=True, timeout=40)
        name = f"{engine} {case} {'twin' if good else 'mistake'}"
        if expectation is None:
            assert run.returncode == 0, (name, run.stderr)
            value = subprocess.check_output([exe], timeout=5, text=True) if rust else run.stdout
            assert value == "3\n", (name, value)
            print(name, "3")
        else:
            assert run.returncode != 0 and not run.stdout, (name, run.stdout)
            first = run.stderr.splitlines()[0]
            assert expectation in first, (name, first)
            if not rust:
                assert f"{case}.vva:{SITES[case]}" in first, first
            print(name, first)


def check(engine, only=None):
    count = 0
    for case in CASES:
        if only and only != case:
            continue
        for good in (True, False):
            check_case(engine, case, good)
            count += 1
    expected = 2 if only else 2*len(CASES)
    assert count == expected > 0
    print(f"{engine} controls expected={expected} completed={count} missing=0 complete")
    return count
