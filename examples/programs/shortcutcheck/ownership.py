"""Each invalid file changes one place in a runnable example."""
from pathlib import Path
import subprocess

CASES = [
    ("local", 2, "map[0].as_str()", "scratch[0].as_str()"),
    ("replace", 5, "map[0].clone()", "&map[0]"),
    ("batch", 2, "choose(&map, &batch)", "batch[0].as_str()"),
    ("moved", 2, "answer.actions.len()", "actions.len()"),
    ("slots", 2, "&mut left, &mut right", "&mut left, &mut left"),
    ("join", 7, "        worker.join();\n", ""),
]


def pairs(root):
    for name, value, before, after in CASES:
        good = Path(__file__).resolve().parent / "fixtures/ownership" / (name + ".vva")
        text = good.read_text()
        assert text.count(before) == 1
        bad = root / (name + "_bad.vva")
        bad.write_text(text.replace(before, after))
        yield name, value, good, bad


# Bind each refusal to its own operation. An error elsewhere is a failure.
EXPECTED = {
    "local": ("1:1: E_BORROW scratch", "3:5: error[E0515]"),
    "replace": ("4:5: E_BORROW map", "4:5: error[E0506]"),
    "batch": ("9:10: E_BORROW batch", "9:10: error[E0505]"),
    "moved": ("5:5: E_MOVE actions", "5:5: error[E0382]"),
    "slots": ("9:25: E_BORROW left", "9:25: error[E0499]"),
    "join": ("5:9: E_OBLIGATION cannot drop worker", None),
}


def reject(cmd, path, expected):
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    first = result.stderr.splitlines()[:1]
    assert result.returncode == 1 and first, (cmd, result.returncode, result.stderr)
    assert first[0].startswith(f"{path}:{expected}"), (expected, first)


def rust_source(root, source):
    path = root / (source.stem + ".rs")
    text = source.read_text().replace("fn main()", "fn answer()")
    path.write_text(text + 'fn main() { println!("{}", answer()); }\n')
    return path


def check_ownership(root, compiler, common, engine, rustc, run):
    binary = root / "answer"
    rust = [rustc, "--edition=2024", "-Awarnings", "--error-format=short", "-o", binary]
    for name, value, good, bad in pairs(root):
        diagnostic, rust_error = EXPECTED[name]
        grants = ["--grant", "threads=1"] if name == "join" else []
        output = run([compiler, "run", good, *common, "--engine", engine, *grants])
        assert output == f"{value}\n", (name, output)
        reject([compiler, "check", bad, *common], bad, diagnostic)
        if rust_error:
            run([*rust, rust_source(root, good)])
            assert run([binary]) == output, name
            wrong = rust_source(root, bad)
            reject([*rust, wrong], wrong, rust_error)
        print("TWIN", engine, name, value, diagnostic, rust_error or "valvalia only")
