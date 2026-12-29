"""Each error changes one line of a passing program. Check the first diagnostic."""
import subprocess

CASES = [
    ("local", "&source[..1]", "&local[..1]", "E0515"),
    ("audit", "let _size = export.len();", "export.clear();", "E0502"),
    ("remove", "let _size = rows.len();", "rows.remove(&1usize);", "E0502"),
    ("loans", "second = &mut row.right", "second = &mut row.left", "E0499"),
    ("moved", "let retry = result;", "let retry = install(answer);", "E0382"),
    ("worker", "let proposed = shared[0] + 1;",
     "shared[0] = 1; let proposed = shared[0];", "E0596"),
]

DIAGNOSTICS = {
    "local": "1:1: E_BORROW local conflicts with shared borrow held by $ (created at 4:5)",
    "audit": "4:5: E_BORROW export conflicts with shared borrow held by audit (created at 3:17)",
    "remove": "6:5: E_BORROW rows conflicts with shared borrow held by row (created at 5:15)",
    "loans": "5:18: E_BORROW row.left conflicts with exclusive borrow held by first (created at 4:17)",
    "moved": "8:25: E_MOVE answer is uninitialized or moved on a reachable path",
    "worker": "5:13: E_BORROW assignment through an immutable place",
}

ADAPTER = """
fn update<W, L, C>(depth: &mut Vec<usize>, worker: W, local: L, commit: C)
where W: FnOnce(&Vec<usize>) -> usize + Send, L: FnOnce(&Vec<usize>) -> usize,
      C: FnOnce(&mut Vec<usize>, usize, usize)
{
    let old = &*depth;
    let (a, b) = std::thread::scope(|s| {
        let handle = s.spawn(move || worker(old));
        let b = local(old);
        (handle.join().unwrap(), b)
    });
    commit(depth, a, b);
}
"""


def rust(name, text):
    if name == "worker":
        return text.replace("threads: Threads", "").replace("std::task::update", "update") + ADAPTER
    return text


def check(engine, compiler, flags, here, out, run):
    for name, good, bad, rust_code in CASES:
        original = (here / "mistakes" / (name + ".vva")).read_text()
        assert original.count(good) == 1
        changed = original.replace(good, bad)
        path = out / f"reject_{name}.vva"
        args = [compiler, "run", path, *flags, "--engine", engine]
        if name == "worker":
            args += ["--grant", "threads=2"]
        for valid, text in [(True, original), (False, changed)]:
            path.write_text(text)
            if valid:
                assert run(args) == b""
            else:
                refused = subprocess.run(args, capture_output=True, timeout=60)
                diag = refused.stderr.decode()
                expected = f"{path}:{DIAGNOSTICS[name]}"
                assert refused.returncode == 1 and diag.splitlines()[0] == expected, (name, diag)
            rs = out / (name + ".rs")
            rs.write_text(rust(name, text))
            exe = out / name
            command = ["rustc", "--edition=2024", rs, "-o", exe]
            if valid:
                run(command)
                assert run([exe]) == b""
            else:
                rejected = subprocess.run(command, capture_output=True, timeout=60)
                assert rejected.returncode == 1 and rust_code in rejected.stderr.decode(), rejected.stderr
                print(name, rust_code, DIAGNOSTICS[name], flush=True)
    print(f"PASS ownership {engine} and Rust, 6 twins and 6 refusals", flush=True)
