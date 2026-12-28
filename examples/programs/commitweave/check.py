"""Cumulative, byte-exact Commit Weave checks. Run from the repository root."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent
COMPILER = os.environ["VALVALIA_COMPILER"]


def sha(data):
    return hashlib.sha1(data).hexdigest()


def digest_cases():
    commands, answers = [], []
    for size in [0, 3, 55, 56, 63, 64, 65, 119, 120, 257]:
        data = bytes(33 + i % 93 for i in range(size))
        commands.append(b"splits " + data + b"\n")
        answers.extend(f"{i} {sha(data)}\n".encode() for i in range(size + 1))
    return b"".join(commands), b"".join(answers)


def frame(tag, body):
    return tag + len(body).to_bytes(4, "big") + body


def objects():
    blob = frame(b"B", b"hi\0\xff")
    entry = b"Bz\0" + sha(blob).encode()
    tree = frame(b"T", entry)
    head = sha(tree).encode() + (45).to_bytes(8, "big")
    root = frame(b"C", head + b"\0first")
    merge = frame(b"C", head + b"\2" + sha(root).encode()*2 + b"merge")
    good = [frame(b"B", b""), blob, frame(b"T", b""), tree, root, merge]
    bad = [(b"", "short 0"), (b"C", "short 1"), (blob[:-1], "length 1"),
           (frame(b"?", b""), "tag 0"), (frame(b"T", b"Q"), "kind 5"),
           (frame(b"T", b"Babc"), "nul 6"), (frame(b"T", b"B..\0"), "label 6"),
           (frame(b"T", entry[:-1]), "short 8"), (frame(b"T", entry*2), "order 49"),
           (frame(b"T", entry[:-1]+b"g"), "hex 47"), (frame(b"C", head), "short 53"),
           (frame(b"C", head[:-1]), "short 45"), (frame(b"C", head+b"\1"), "short 54")]
    script = "".join(f"record {b.hex()}\n" for b in good + [x for x, _ in bad])
    answers = "".join(f"record {sha(b)} {b.hex()}\n" for b in good)
    answers += "".join(f"error {error}\n" for _, error in bad)
    return script.encode(), answers.encode()


def rust(work, script):
    compiler = os.environ.get("RUSTC", str(Path.home() / ".cargo/bin/rustc"))
    exe = work / "model"
    subprocess.run([compiler, "--edition=2021", HERE / "model.rs", "-o", exe],
                   check=True, timeout=45)
    return subprocess.run([exe], input=script, stdout=subprocess.PIPE,
                          check=True, timeout=60).stdout


def compare(label, got, expected):
    if got != expected:
        n = next((i for i, (a, b) in enumerate(zip(got, expected)) if a != b),
                 min(len(got), len(expected)))
        raise AssertionError(f"{label} at byte {n}: got {got[n:n+100]!r}, expected {expected[n:n+100]!r}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 3), required=True)
    args = parser.parse_args()
    start = time.monotonic()
    Path("target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir="target") as tmp:
        work = Path(tmp)
        script, expected = digest_cases()
        other, oracle = objects() if args.through >= 2 else (b"", b"")
        compare("rust", rust(work, other), oracle)
        script += other
        expected += oracle
        (work / "expected").write_bytes(expected)
        cmd = [COMPILER, "run", HERE / "main.vva", "--engine", args.engine,
               "--grant", "input", "--grant", "out"]
        got = subprocess.run(cmd, input=script, stdout=subprocess.PIPE, check=True,
                             timeout=120).stdout
        compare("trace", got, (work / "expected").read_bytes())
        print(f"PASS {args.engine} through {args.through}, {len(got.splitlines())} lines, "
              f"{time.monotonic() - start:.3f}s")


if __name__ == "__main__":
    main()
