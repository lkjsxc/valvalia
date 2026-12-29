"""Run from repository root. Each comparison includes the entire output."""
import argparse
import os
from pathlib import Path
import subprocess

from oracle import expected
from histories import histories
from mutation import omission
from speed import measurements
import mistakes
import threads

HERE = Path(__file__).resolve().parent
WORK = Path("target/lockwatch")
V = Path(os.environ["VALVALIA_COMPILER"])
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]
GRANTS = ["--grant", "input", "--grant", "out"]


def fixture(name):
    return (HERE / "fixtures" / (name + ".txt")).read_text().rstrip("\n")


def cases(n):
    yield fixture("trace")
    yield "trace\n" + "\n".join(f"begin {i}" for i in range(1, 26))
    yield "trace\nbegin +2\ncancel " + "9" * 30 + "\n" + "x" * 129 + "\nresolve" * 96
    yield "unknown"
    if n >= 2:
        yield fixture("locks")
        yield "replay\n" + "\n".join(f"begin {i}\nrequest {i} X R" for i in range(1, 18))
        yield "replay\nbegin 5" + "".join(
            f"\nrequest 5 {a}{b} W" for a in "ab" for b in "abcdefghijklmnopq")
    if n >= 3:
        yield fixture("fifo")
    if n >= 4:
        yield fixture("blockers")
    if n >= 5:
        yield fixture("choice")
        yield fixture("reader")
    if n >= 6:
        yield fixture("two")
        yield from reader_pair()
        all_pairs = list(histories())
        assert len(set(all_pairs)) == len(all_pairs) == 384
        yield from all_pairs
    if n >= 7:
        yield fixture("delta")
        for name in ("fifo", "two", "blockers", "locks"):
            yield fixture(name).replace("replay", "verify", 1)

    if n >= 8:
        yield fixture("multi")
        for count in range(1, 5):
            for name in ("locks", "two", "fifo"):
                yield fixture(name).replace("replay", f"slots {count}", 1)

    if n >= 9:
        yield fixture("opposite")
        yield fixture("old")
        yield fixture("opposite")
        for header in ("capture 9", "probe 9"):
            yield fixture("multi").replace("slots 2", header, 1)

    if n >= 10:
        case = fixture("history")
        varied = case.replace("sHELF", "shelf").replace("DESK", "dEsK")
        assert case != varied and expected(case) == expected(varied)
        yield case
        yield varied
        yield case.replace("audit 2 9", "audit 3 11")
        yield case.replace("audit 2 9", "audit 2 88")
        yield fixture("choice").replace("replay", "audit 8 10")


def reader_pair():
    writer = fixture("reader") + "\nresolve"
    return writer, writer.replace("3 X W", "3 X R")


def run(cmd, data=b"", timeout=600):
    return subprocess.run(cmd, input=data, stdout=subprocess.PIPE, check=True, timeout=timeout).stdout


def compare(label, actual, want):
    (WORK / (label + ".actual")).write_bytes(actual)
    if actual != want:
        a, b = actual.splitlines(keepends=True), want.splitlines(keepends=True)
        index = next((i for i, pair in enumerate(zip(a, b)) if pair[0] != pair[1]), min(len(a), len(b)))
        raise AssertionError(f"{label} line {index+1} got {a[index:index+2]} expected {b[index:index+2]}")


def profile(engine, rust):
    blocks = [fixture(name) for name in ("hot", "sparse", "churn")]
    data = ("\n--\n".join(blocks) + "\n").encode()
    (WORK / "profile.input").write_bytes(data)
    cmd = [V, "run", HERE / "profile.vva", *FLAGS, "--engine", engine, *GRANTS, "--grant", "clock"]
    outputs = [("rust", run([rust, "--profile"], data)), (engine, run(cmd, data))]
    measurements(engine, blocks, outputs, WORK, compare)


def check(engine, n):
    blocks = list(cases(n))
    data = ("\n--\n".join(blocks) + "\n").encode()
    history = set()
    want = "".join(expected(block, history) for block in blocks).encode()
    assert 0 < len(data) <= 262144 and 0 < len(want) <= 8388608
    WORK.mkdir(parents=True, exist_ok=True)
    (WORK / "input").write_bytes(data)
    (WORK / "expected").write_bytes(want)
    rust = WORK / "model"
    run(["rustc", "-O", "--edition=2021", HERE / "model.rs", "-o", rust])
    compare("rust", run([rust], data), want)
    cmd = [V, "run", HERE / "main.vva", *FLAGS, "--engine", engine, *GRANTS]
    compare(engine, run(cmd, data), want)
    if n >= 6:
        def execute(path, batch):
            return run([V, "run", path, *FLAGS, "--engine", engine, *GRANTS], batch)
        omission(HERE, WORK, reader_pair(), execute, compare)
    if n >= 11:
        profile(engine, rust)
    if n >= 12:
        mistakes.verify(HERE, WORK, V, FLAGS, engine)
    if n >= 13:
        threads.verify(engine, rust, V, FLAGS, GRANTS, HERE, WORK, fixture, run, compare)
    print(f"complete through {n} {engine} and Rust: {len(blocks)}/{len(blocks)} traces, "
          f"{len(want.splitlines())} lines each")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True, choices=range(1, 14))
    args = parser.parse_args()
    try:
        check(args.engine, args.through)
    except Exception as failure:
        print(f"failed through {args.through} {args.engine}: {failure}")
        raise
