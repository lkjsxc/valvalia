"""Each exact source edit first needs a runnable, positive control."""
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
# Each item specifies one local edit, the refusal site and Rust's result.
EDITS = {
    "lend": ("    (row, col)", "    (row, row)", "E_BORROW", 3, "E0499"),
    "resize": ("    saved as usize", "    block[0] as usize", "E_BORROW", 5, "E0502"),
    "twice": ("    installed\n", "    proposal.consume()\n", "E_MOVE", 9, "E0382"),
    "forget": ("        col.consume();", "", "E_OBLIGATION", 10, None),
    "batch": ("    delivered\n", "    updates[0]\n", "E_MOVE", 5, "E0382"),
    "workers": ("dispatch(left, right)", "dispatch(left, left)", "E_BORROW", 11, "E0499"),
}


def sources(work):
    suite = work / "twins"
    suite.mkdir()
    for name, (old, new, code, line, rust_code) in EDITS.items():
        good = (HERE / "twins" / (name + ".vva")).read_text()
        assert good.count(old) == 1
        bad = good.replace(old, new)
        for stem, text, expectation in [(name, good, "value 42"),
                                        (name + "_bad", bad, f"reject {code} {line}")]:
            (suite / (stem + ".vva")).write_text(text + "// expect: " + expectation + "\n")
            rust = text.replace("linear struct", "struct")
            path = work / (stem + ".rs")
            path.write_text(rust + "fn main() { assert_eq!(probe(),42); }\n")
            exe = work / stem
            p = subprocess.run(["rustc", "--edition=2021", path, "-o", exe],
                               capture_output=True, timeout=15)
            if stem == name or rust_code is None:
                assert p.returncode == 0, p.stderr
                subprocess.run([exe], check=True, timeout=5)
            else:
                assert p.returncode != 0 and f"error[{rust_code}]" in p.stderr.decode(), p.stderr
    return suite


def check(engine, compiler, flags, work, run):
    suite = sources(work)
    result = run([compiler, "test", suite, *flags, "--jobs", "1", "--engine", engine])
    assert "12 cases, 12 route checks, 0 pending" in result, result
    print("twins", engine, result.strip())
