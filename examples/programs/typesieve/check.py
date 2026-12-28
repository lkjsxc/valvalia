"""Compare written answers, the shared Rust witness and a single valvalia engine."""
import argparse
import difflib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from oracle import inference_cases, coverage_cases

HERE = Path(__file__).resolve().parent
TARGET = Path("target").resolve()
TARGET.mkdir(exist_ok=True)
COMPILER = os.environ["VALVALIA_COMPILER"]


def witness(tmp):
    # Let rustc see the same source, substituting only the capability entry.
    for file in HERE.glob("*.vva"):
        (tmp / file.with_suffix(".rs").name).symlink_to(file)
    modules = (HERE / "main.vva").read_text().split("pub fn main")[0]
    root = tmp / "model.rs"
    root.write_text(modules + """
fn main() {
    let input = std::io::read_to_string(std::io::stdin()).unwrap();
    if let Some(body) = input.strip_prefix("modules-serial\\n") {
        let (a, b) = body.split_once("\\n%%\\n").unwrap();
        print!("{}", analysis::combine(&analysis::module(a), &analysis::module(b)));
    } else {
        print!("{}", driver::batch(&input));
    }
}
""")
    exe = tmp / "rust"
    subprocess.run(["rustc", "--edition=2021", "-Awarnings", root, "-o", exe],
                   check=True, timeout=30)
    return [exe]


def command(engine, main=HERE / "main.vva"):
    return [COMPILER, "run", main, "--engine", engine, "--no-store",
            "--grant", "input", "--grant", "out"]


class OutputMismatch(AssertionError):
    def __init__(self, name, actual):
        super().__init__(name)
        self.actual = actual


def compare(cmd, data, want, name, timeout=90):
    start = time.monotonic()
    result = subprocess.run(cmd, input=data.encode(), stdout=subprocess.PIPE,
                            timeout=timeout, check=True)
    elapsed = time.monotonic() - start
    got = result.stdout.decode()
    if got != want:
        print("".join(difflib.unified_diff(want.splitlines(True),
              got.splitlines(True), "expected", name))[:2500], file=sys.stderr)
        raise OutputMismatch(name, got)
    print(f"{name} {elapsed:.3f}s", flush=True)
    return elapsed


def check(engine, stage, tmp):
    cases = []
    for i in range(1, stage + 1):
        rows = (HERE / f"{i:02d}.jsonl").read_text().splitlines()
        assert rows
        cases.extend(map(json.loads, rows))
    if stage >= 5:
        cases.extend(inference_cases())
    if stage >= 8:
        cases.extend(coverage_cases())
    data = "\n%%\n".join(mode + "\n" + text for mode, text, _ in cases)
    want = "".join(answer + "\n" for _, _, answer in cases)
    rust = witness(tmp)
    compare(rust, data, want, "rust")
    compare(command(engine), data, want, engine)
    if stage >= 13:
        from threads import verify as verify_threads
        verify_threads(engine, COMPILER, command(engine), rust, compare, tmp)
    if stage >= 12:
        from ownership import verify
        verify(tmp, COMPILER, engine)
    if stage >= 11:
        from speed import measure
        measure(engine, rust, command(engine))
    print(f"complete through {stage} {len(cases)}/{len(cases)} cases")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True, choices=range(1, 14))
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory(dir=TARGET) as directory:
            check(args.engine, args.through, Path(directory))
    except Exception as exc:
        print(f"failed {args.engine} through {args.through} "
              f"0/1 complete batches ({exc})", file=sys.stderr)
        raise
