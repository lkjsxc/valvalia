"""Cumulative differential checks. Run at the repository root."""
import argparse
import difflib
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
COMPILER = os.environ["VALVALIA_COMPILER"]


def run(command, data="", timeout=45):
    result = subprocess.run(command, input=data, capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        raise AssertionError(f"{command} exited {result.returncode}\n{result.stderr[:1500]}\n{result.stdout[:500]}")
    return result.stdout


def cases():
    yield "spacing", "  fn  001 -8\n\nblock 0\n lit 7 -2147483648\nret 7 0\nend"
    for path in sorted((HERE / "fixtures").glob("*.lp")):
        yield path.stem, path.read_text()
    for i, bad in enumerate([
        "", "fun 2", "fn a 7", "fn 2 1\nend", "fn 0 0\nblock 1",
        "fn 7 -1\nblock 0\nret 1 1", "fn 0 1\nret 0 1",
        *["fn 0 1\nblock 0\n" + line + "\nend" for line in [
            "end", "bad", "in 1 2", "ret 32 0", "go 0", "go 1",
            "br 1 1 512", "lit 0 2147483648", "add 0 1", "lt -1 2 0",
        ]],
    ]):
        yield f"error{i}", bad


def compare(name, expected, actual):
    if actual != expected:
        diff = difflib.unified_diff(expected.splitlines(True), actual.splitlines(True),
                                    "rust", "valvalia", n=2)
        raise AssertionError(f"{name}\n{''.join(diff)[:1200]}")


def check(engine, stage, tmp):
    oracle = str(tmp / "oracle")
    run(["rustc", "--edition=2021", "-O", str(HERE / "oracle.rs"), "-o", oracle])
    specimens = list(cases())
    data = f"{stage}\n" + "%".join(s for _, s in specimens)
    expected = run([oracle], data)
    command = [COMPILER, "run", str(HERE / "main.vva"), "--engine", engine,
               "--grant", "input", "--grant", "out"]
    actual = run(command, data)
    for result in [actual, expected]:
        assert result.count("%\n") == len(specimens) and result.endswith("%\n")
    for (name, _), want, got in zip(specimens, expected.split("%\n"), actual.split("%\n")):
        compare(name, want, got)
    print(f"PASS {engine} through {stage} complete {len(specimens)}/{len(specimens)} cases")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 2), required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(dir="target") as path:
        check(args.engine, args.through, Path(path))
