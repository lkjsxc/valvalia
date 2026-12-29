"""Single-site source changes, with the same working context for each pair."""

CASES = {
    "local_row": ("""fn tile(row: &[usize]) -> &usize {
    let temp = vec![2usize];
    &row[0]
}
fn test() -> usize { *tile(&[2usize]) }
""", "&row[0]", "&temp[0]", "E0515"),
    "resize": ("""fn test() -> usize {
    let mut row = vec![2usize];
    let cell = &row[0];
    let value = *cell;
    row.push(3);
    value
}
""", "    value\n", "    *cell\n", "E0502"),
    "local_pad": ("""struct Pad { id: usize }
struct Net { pad: Pad }
fn selector() -> impl Fn(&Net) -> &Pad {
    |n| { let local = Pad { id: 2 }; &n.pad }
}
fn test() -> usize {
    let net = Net { pad: Pad { id: 2 } };
    let pick = selector();
    pick(&net).id
}
""", "&n.pad", "&local", "E0515"),
    "moved": ("""fn test() -> usize {
    let path = vec![2usize];
    let stored = path;
    stored[0]
}
""", "stored[0]", "path[0]", "E0382"),
    "write": ("""fn test() -> usize {
    let mut board = vec![1usize];
    let snapshot = &board;
    let (job, here) = std::task::spawn(
        move || snapshot[0],
        move || snapshot[0]);
    job.join() + here
}
""", "move || snapshot[0]", "|| { board[0] = 1; board[0] }", "E0499"),
    "unjoined": ("""fn test() -> usize {
    let (job, here) = std::task::spawn(|| 1usize, || 1usize);
    job.join() + here
}
""", "job.join()", "1usize", None),
}


def source(name, bad, rust):
    base, old, new, _ = CASES[name]
    assert old in base
    s = base.replace(old, new) if bad else base
    if rust:
        if name == "write":
            s = s.replace("let (job, here) = std::task::spawn(", "std::thread::scope(|scope| {\n    let job = scope.spawn(")
            s = s.replace(",\n        move || snapshot[0]);", ");\n    let here = snapshot[0];")
            s = s.replace(",\n        || { board[0] = 1; board[0] });", ");\n    let here = { board[0] = 1; board[0] };")
            s = s.replace("job.join() + here", "job.join().unwrap() + here\n    })")
        return s + "fn main() { assert_eq!(test(), 2); }\n"
    return s + "fn main() -> usize { test() }\n"

EXPECTED = {
    "local_row": "1:1: E_BORROW temp conflicts",
    "resize": "5:5: E_BORROW row conflicts",
    "local_pad": "4:9: E_BORROW local conflicts",
    "moved": "4:5: E_MOVE path",
    "write": "6:9: E_BORROW board conflicts",
    "unjoined": "1:1: E_OBLIGATION cannot drop job",
}


def check(engine, compiler, flags, work, run):
    import subprocess
    for name, (_, _, _, rust) in CASES.items():
        for lang in ["vva", "rs"] if rust else ["vva"]:
            good = work / f"{name}_good.{lang}"
            bad = work / f"{name}_bad.{lang}"
            good.write_text(source(name, False, lang == "rs"))
            bad.write_text(source(name, True, lang == "rs"))
            if lang == "rs":
                exe = work / "twin"
                cmd = ["rustc", "-Awarnings", "--edition=2021", "-o", exe]
                run(cmd + [good])
                run([exe])
                negative = cmd + [bad]
                required = f"error[{rust}]"
            else:
                output = run([compiler, "run", good, *flags, "--engine", engine])
                assert output.strip() == b"2", (name, output)
                negative = [compiler, "check", bad, *flags]
                required = f"{bad.name}:{EXPECTED[name]}"
            p = subprocess.run(negative, capture_output=True, timeout=35)
            diagnostics = (p.stderr + p.stdout).decode()
            if p.returncode != 1 or required not in diagnostics:
                raise AssertionError((bad.name, required, p.returncode, diagnostics))
            print(name, lang, "twin=2", required)
