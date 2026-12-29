"""Each error is one edit to an executed passing example."""
from pathlib import Path
import re
import subprocess

# name, edit, Rust error, valvalia error and offending line
CASES = [
    ("local", "&source[..1]", "&local[..1]", "E0515", "E_BORROW", 1),
    ("replace", 'assert!(tokens[0] == "a");\n    file = String::from("xyz");',
     'file = String::from("xyz");\n    assert!(tokens[0] == "a");', "E0506", "E_BORROW", 4),
    ("row", 'assert!(row.1 == "x");\n    pairs.push(("b", "y"));',
     'pairs.push(("b", "y"));\n    assert!(row.1 == "x");', "E0502", "E_BORROW", 4),
    ("moved", "n == 1", "n == hits.len()", "E0382", "E_MOVE", 7),
    ("cursors", "move || step(&mut a), move || step(&mut b)",
     "|| step(&mut a), || step(&mut a)", "E0499", "E_BORROW", 8),
    ("join", "n + local", "n + answer.join()", "E0382", "E_MOVE", 4),
]


def rust(text):
    # Rust returns a handle inside a scope. Only the scope, spawn and
    # join syntax change. The same edit is applied before translation.
    if "std::task::spawn" not in text:
        return text
    return re.sub(r"let \(answer, local\) = std::task::spawn\((.*), (.*)\);",
                  r"std::thread::scope(|scope| { let answer = scope.spawn(\1); let local = (\2)();", text
                  ).replace(".join()", ".join().unwrap()").rstrip()[:-1] + "}); }\n"


def specimens(work):
    for name, src, dst, rust_code, code, line in CASES:
        good = (Path(__file__).parent / "ownership" / (name + ".vva")).read_text()
        assert good.count(src) == 1
        bad = good.replace(src, dst)
        for suffix, source in [("ok", good), ("bad", bad)]:
            stem = work / (name + "_" + suffix)
            stem.with_suffix(".vva").write_text(source)
            stem.with_suffix(".rs").write_text(rust(source))
        yield name, rust_code, code, line


def check(work, compiler, flags, engine):
    for name, rust_code, code, line in specimens(work):
        for suffix in ("ok", "bad"):
            stem = work / (name + "_" + suffix)
            binary = stem.with_suffix(".rust")
            for cmd in ([compiler, "run", stem.with_suffix(".vva"), *flags, "--engine", engine],
                        ["rustc", "--edition", "2021", "-Awarnings", stem.with_suffix(".rs"), "-o", binary]):
                result = subprocess.run(cmd, capture_output=True, timeout=45)
                if suffix == "ok":
                    if result.returncode or result.stdout:
                        raise AssertionError((stem, result.stderr))
                    if cmd[0] == "rustc":
                        subprocess.run([binary], check=True, timeout=10)
                else:
                    err = result.stderr.decode()
                    if cmd[0] == "rustc":
                        expected = rf"^error\[{rust_code}\]"
                    else:
                        expected = rf"^.*{name}_bad.vva:{line}:\d+: {code} "
                    if result.returncode != 1 or result.stdout or not re.match(expected, err):
                        raise AssertionError((stem, expected, err))
        print("twins", name, code, line, rust_code)
