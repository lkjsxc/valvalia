"""Produce each good twin from one local edit in the refused source."""
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
CASES = {
    "erase": ("    tracks.remove(&1usize);", "", "E0499"),
    "twice": ("second = &mut t.history", "second = &mut t.totals", "E0499"),
    "parent": ("parent.history.push(4);\n    child.history.push(3);",
               "child.history.push(3);\n    parent.history.push(4);", "E0499"),
    "local": ("&frame[0]", "&input[0]", "E0515"),
    "moved": ("publish(table)", "publish(table.clone())", "E0382"),
    "workers": (", update(&mut a)", ", update(&mut b)", "E0499"),
}


def rust(code, case):
    if case == "workers":
        for name in ("a", "b"):
            code = code.replace("par { update(&mut a), update(&mut " + name + ") }",
                                "std::thread::scope(|s| { let h = s.spawn(|| update(&mut a)); "
                                "let y = update(&mut " + name + "); (h.join().unwrap(), y) })")
    return code.replace("fn main()", "fn test()") + "fn main(){assert_eq!(test(),7);}\n"


def examine(compiler, flags, engine, work):
    work.mkdir(exist_ok=True, parents=True)
    for name, (old, new, rust_error) in CASES.items():
        code = (HERE / "refusals" / (name + ".vva")).read_text()
        assert code.count(old) == 1
        for good, source in [(True, code.replace(old, new)), (False, code)]:
            path = work / (name + ("_good" if good else "_bad"))
            path.with_suffix(".rs").write_text(rust(source, name))
            path.with_suffix(".vva").write_text(source)
            r = subprocess.run(["rustc", "--edition=2021", "-Awarnings", path.with_suffix(".rs"),
                                "-o", path], capture_output=True, timeout=20)
            v = subprocess.run([compiler, "run", path.with_suffix(".vva"), *flags,
                                "--engine", engine], capture_output=True, timeout=30)
            print(name, good, "Rust", r.returncode, r.stderr.decode().splitlines()[:1],
                  engine, v.returncode, v.stdout, v.stderr.decode().splitlines()[:1], flush=True)
            if good:
                assert r.returncode == 0 and v.returncode == 0, (r.stderr, v.stderr)
                subprocess.run([path], timeout=5, check=True)
                assert v.stdout == b"7\n"
            else:
                assert r.returncode == 1 and f"error[{rust_error}]" in r.stderr.decode()
                site, message = EXPECTED[name]
                first = v.stderr.decode().splitlines()[0]
                assert v.returncode == 1 and not v.stdout
                assert f"{name}_bad.vva:{site}: {message}" in first, first


EXPECTED = {
    "erase": ("6:5", "E_BORROW tracks conflicts with exclusive borrow held by edit"),
    "twice": ("5:18", "E_BORROW t.history conflicts with exclusive borrow held by first"),
    "parent": ("6:5", "E_BORROW parent.history.* conflicts with exclusive borrow held by child.history"),
    "local": ("1:1", "E_BORROW frame conflicts with shared borrow held by $ (created at 3:5)"),
    "moved": ("5:13", "E_MOVE table[$] is uninitialized or moved"),
    "workers": ("6:47", "E_BORROW a conflicts with exclusive borrow held by $ (created at 6:31)"),
}
