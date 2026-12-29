"""Change one use at a time in the same passing program."""
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent / "mistakes"
GOOD = (ROOT / "good.vva").read_text()
CHANGES = {
    "twice": ("len + len", "len + job.settle()"),
    "early": ("return job.settle()", "return 2"),
    "loan": ("let len = name.len();\n    let settled = job.settle();",
             "let settled = job.settle();\n    let len = name.len();"),
    "edit": ("let old = *view;\n    members[0] = 0;", "members[0] = 0;\n    let old = *view;"),
    "join": ("one + other", "one + answer.join()"),
    "output": ("spawn(|| 1usize, || ());", 'spawn(move || { out.write(b"ok\\n"); 1usize }, || ());'),
}


def change(source, name):
    old, new = CHANGES[name]
    assert source.count(old) == 1
    source = source.replace(old, new)
    if name == "output":
        source = source.replace('    out.write(b"ok\\n");', '')
    return source


REFUSAL = {
    "twice": "twice.vva:10:11: E_MOVE job is uninitialized or moved",
    "early": "early.vva:14:16: E_OBLIGATION cannot drop job",
    "loan": "loan.vva:20:19: E_BORROW job conflicts with shared borrow held by name",
    "edit": "edit.vva:27:5: E_BORROW members[$] conflicts with shared borrow held by view",
    "join": "join.vva:34:11: E_MOVE answer is uninitialized or moved",
    "output": "task.vva:31:25: E_AUTHORITY par cannot transfer capabilities",
}

RUST = {"twice": "E0382", "loan": "E0505", "edit": "E0502", "join": "E0382"}


def rust(source, worker):
    # Use ordinary ownership, a scoped Rust handle and a movable writer.
    header, tasks = source.split("fn join()")
    join, main = tasks.split("pub fn main(mut out: Stdout, threads: Threads) {")
    join = join.replace("let (answer, other) = std::task::spawn(|| 3usize, || 4usize);",
                        "std::thread::scope(|s| { let answer = s.spawn(|| 3usize); let other = 4usize;")
    join = join.replace("answer.join()", "answer.join().unwrap()").rstrip()[:-1] + "}) }"
    main = main.split("let (answer, ())")[0]
    write = 'let mut out = std::io::stdout(); out.write_all(b"ok\\n").unwrap();'
    if worker:
        write = ('let mut out = std::io::stdout(); std::thread::scope(|s| { '
                 's.spawn(move || out.write_all(b"ok\\n").unwrap()).join().unwrap(); });')
    return ("use std::io::Write;\n" + header.replace("linear struct", "struct")
            + "fn join()" + join + "fn main() {" + main + write + "}")


def check(engine, work, compiler, flags, run):
    passing = [compiler, "run", ROOT / "good.vva", *flags, "--engine", engine,
               "--grant", "out", "--grant", "threads=2"]
    assert run(passing) == b"ok\n"
    for case in ["good", *CHANGES]:
        source = GOOD if case == "good" else change(GOOD, case)
        if case != "good":
            path = work / (case + ".vva")
            path.write_text(source)
            p = subprocess.run([compiler, "check", path, *flags], capture_output=True, timeout=30)
            assert p.returncode > 0 and REFUSAL[case] in p.stderr.decode(), (case, p)
        twin = work / (case + ".rs")
        twin.write_text(rust(source, case == "output"))
        binary = work / (case + "-rust")
        cmd = ["rustc", "--edition=2021", twin, "-o", binary]
        result = subprocess.run(cmd, capture_output=True, timeout=20)
        if case in RUST:
            assert result.returncode > 0 and f"error[{RUST[case]}]" in result.stderr.decode(), result
        else:
            assert result.returncode == 0 and run([binary]) == b"ok\n", result
    print("Six targeted valvalia refusals, shared passing source, Rust rejects four")
