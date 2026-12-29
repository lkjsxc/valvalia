"""One local change per rejection. Use the same marked source in Rust."""
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
# Name, pass fragment, changed fragment, valvalia diagnostic and line, Rust.
PAIRS = [
    ("cut_twice", "Segment::new(4).cut()", "first.cut()", "E_MOVE", 9, "E0382"),
    ("abandon", "return piece + tail.save();", "return piece;", "E_OBLIGATION", 14, None),
    ("rack_move", "rack.push(tail);", "rack.push(tail); count += tail.size();",
     "E_MOVE", 12, "E0382"),
    ("view", "length + before - 7", "length + *view - 7", "E_BORROW", 12, "E0505"),
    ("batch", "    received\n", "    received + batch.plan[0]\n", "E_MOVE", 7, "E0382"),
    ("join", "worker + local", "worker + handle.join()", "E_MOVE", 5, "E0382"),
]


def make(work):
    folder = work / "twins"
    folder.mkdir()
    for name, old, new, code, line, _ in PAIRS:
        good = (HERE / "tests" / (name + ".vva")).read_text()
        assert good.count(old) == 1
        bad = good.replace(old, new).replace("value 7", f"reject {code} {line}")
        (folder / (name + "_ok.vva")).write_text(good)
        (folder / (name + "_bad.vva")).write_text(bad)
    return folder


def rust_source(code):
    text = code.replace("linear struct", "struct")
    if "std::task::spawn" in text:
        text = text.replace("let (handle, local) = std::task::spawn(|| 4usize, || 3usize);",
                            "std::thread::scope(|scope| { let handle = scope.spawn(|| 4usize); let local = 3usize;")
        text = text.replace("handle.join()", "handle.join().unwrap()").rstrip()[:-1] + "}) }"
    return text + '\nfn main() { println!("{}", probe()); }\n'


def check(work, execute, compiler, flags, engine):
    folder = make(work)
    status = execute([compiler, "test", folder, *flags, "--jobs", "1", "--engine", engine])
    assert "12 cases, 12 route checks, 0 pending" in status, status
    print(status.strip())
    for name, _, _, _, _, rust_error in PAIRS:
        for version in ["ok", "bad"]:
            source = folder / f"{name}_{version}.vva"
            rust = source.with_suffix(".rs")
            rust.write_text(rust_source(source.read_text()))
            exe = work / "rust-pair"
            p = subprocess.run(["rustc", "--edition=2021", rust, "-o", exe],
                               capture_output=True, text=True, timeout=30)
            if version == "bad" and rust_error:
                assert p.returncode == 1 and f"error[{rust_error}]" in p.stderr, p.stderr
            else:
                assert p.returncode == 0, p.stderr
                expected = "3" if version == "bad" else "7"
                assert execute([exe]).strip() == expected
    print("Rust twins 6 passing, 5 refused, early return accepted")
    return 2 * len(PAIRS)
