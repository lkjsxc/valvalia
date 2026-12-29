"""Independent byte-for-byte checks. Run from the repository root."""
import argparse
import os
from pathlib import Path
import subprocess
from oracle import shared

HERE = Path(__file__).resolve().parent
WORK = Path("target/pluralcheck")
WORK.mkdir(parents=True, exist_ok=True)
V = Path(os.environ["VALVALIA_COMPILER"])
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]


def frame(mode, a, b):
    return f"{mode}\n@\nK\t{a}\n@fr\nK\t{b}\n.\n"


def cases(stage):
    yield (HERE / "fixtures/keys.txt").read_text(), "zz Count missing\nzz File missing\nzz Item extra\n"
    yield "keys 0\n@\na\t\n@z\n@Z\nb\tfoo\n.\n", "Z a missing\nZ b extra\nz a missing\n"
    yield frame("keys 1000000000", "x", "y"), ""
    yield frame("keys 1000000001", "", ""), "error request 1 6 maximum\n"
    yield frame("keys -1", "", ""), "error request 1 6 maximum\n"
    for rows, error in [
        ("@fr\n@fr", "request 4 2 duplicate"),
        ("@frx1", "request 3 5 locale"),
        ("@", "request 3 2 locale"),
        ("A\tx", "request 1 1 translation"),
        ("a\tx\na\ty\n@fr", "source 2 1 duplicate"),
        ("@fr\na\t\na\t", "fr 2 1 duplicate"),
        ("@fr\n\tt", "fr 1 1 key"),
        ("@fr\nbad", "fr 1 4 tab"),
        ("@fr\nK\ta\tb", "fr 1 4 printable"),
        ("a9\tx\n@fr", "source 1 2 key"),
        ("@fr\nK\t" + "x" * 513, "fr 1 515 length"),
        ("\n".join("@" + c for c in "abcdefghi"), "request 11 1 locales"),
    ]:
        yield f"keys 0\n@\n{rows}\n.\n", f"error {error}\n"


def run(cmd, data=b"", timeout=45):
    result = subprocess.run(cmd, input=data, stdout=subprocess.PIPE, timeout=timeout)
    result.check_returncode()
    return result.stdout


def compare(label, got, expected, requests):
    (WORK / label).write_bytes(got)
    if got != expected:
        a, b = got.split(b".\n"), expected.split(b".\n")
        i = next(i for i in range(max(len(a), len(b))) if a[i:i+1] != b[i:i+1])
        raise AssertionError(f"{label} case {i} {requests[i:i+1]!r} got {a[i:i+1]!r}, want {b[i:i+1]!r}")


def check(engine, stage):
    twins = list(shared(stage))
    examples = list(cases(stage))
    examples.extend((frame(cmd, a, b), expected) for cmd, a, b, expected in twins)
    requests, outputs = zip(*examples)
    data = "".join(requests).encode()
    expected = "".join(s + ".\n" for s in outputs).encode()
    (WORK / "input").write_bytes(data)
    (WORK / "expected").write_bytes(expected)
    cmd = [V, "run", HERE / "main.vva", *FLAGS, "--engine", engine,
           "--grant", "input", "--grant", "out"]
    if twins:
        model = WORK / "model"
        run(["rustc", "--edition=2021", "-O", HERE / "model.rs", "-o", model])
        lines = [f"{cmd}\t{a}\t{b}\n" for cmd, a, b, _ in twins]
        answers = "".join(expected + ".\n" for _, _, _, expected in twins).encode()
        compare("rust", run([model], "".join(lines).encode()), answers, lines)
        print(f"Rust matched {len(twins)} replies")
    compare(engine, run(cmd, data), expected, requests)
    print(f"PASS {engine} through {stage}, complete {len(outputs)}/{len(requests)} replies")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=("interpreter", "native"))
    parser.add_argument("--through", type=int, required=True, choices=range(1, 3))
    args = parser.parse_args()
    check(args.engine, args.through)
