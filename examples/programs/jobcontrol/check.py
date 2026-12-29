"""Run from the repository with VALVALIA_COMPILER set to the selected binary."""
import argparse
import os
import shutil
from pathlib import Path
import subprocess
import tempfile
from itertools import zip_longest, product

from oracle import expected
import timings

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
TARGET = ROOT / "target" / "jobcontrol"
V = Path(os.environ["VALVALIA_COMPILER"])
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]


def run(args, data=b"", timeout=40):
    process = subprocess.run(args, input=data, stdout=subprocess.PIPE, timeout=timeout, cwd=ROOT)
    process.check_returncode()
    return process.stdout


def compare(who, actual, answer):
    if actual == answer:
        return
    for i, (a, b) in enumerate(zip_longest(actual.splitlines(True), answer.splitlines(True)), 1):
        if a != b:
            raise AssertionError(f"{who} row {i}: got {a!r}, expected {b!r}")


def cases(n, exhaustive=False):
    for path in sorted((HERE / "fixtures").glob("*.log")):
        if int(path.stem) <= n:
            for part in path.read_text().split("\n.\n"):
                yield part.splitlines()
    if n >= 4:
        yield (HERE / "fixtures/04-extra.txt").read_text().splitlines()
    if n >= 6:
        yield [cmd for s in range(1, 65) for cmd in
               ("launch 1 tiny bg 1", f"exit 1 {s} 1 7", f"wait 1 {s}")] + ["launch 1 full bg 1"]
    if n >= 10:
        trace = (HERE / "fixtures/10.log").read_text().splitlines()
        # Independently cut the log at the first divergence and the release.
        for end in [5, 6, 10, 11, 20, 22]:
            yield trace[:end] + ["why-interrupt"]
    if exhaustive:
        moves = [f"{op} 1 1 {pid}" + (f" {code}" if op == "exit" else "")
                 for pid, code in [(1, 3), (2, 7)] for op in ["stop", "continue", "exit"]]
        for sequence in product(moves, repeat=4):
            yield ["launch 1 ab fg 1 2", *sequence, "interrupt", "wait 1 1"]
    yield ["x" * 257, "launch 1 ok bg 9"]


def encode(logs):
    return "".join("\n".join(lines) + "\n.\n" for lines in logs).encode()


def mutation(command, work):
    logs = [p.splitlines() for p in (HERE / "fixtures/04.log").read_text().split("\n.\n")]
    answer = expected(logs)
    changed = work / "early"
    changed.mkdir()
    for src in HERE.glob("*.vva"):
        shutil.copy(src, changed / src.name)
    source = changed / "terminal.vva"
    good = "if job.tally.running == 0 {"
    assert source.read_text().count(good) == 1
    source.write_text(source.read_text().replace(good, "if event.op == log::STOP || job.tally.running == 0 {"))
    actual = run([*command[:2], changed / "main.vva", *command[3:]], encode(logs))
    right, control = answer.split(b".\n", 1)
    wrong, twin = actual.split(b".\n", 1)
    compare("negative control", twin, control)
    assert b"deliver []" in twin
    assert b"deliver [9, 2]" in right and b"deliver []" in wrong
    fixed = wrong.replace(b"tty=0:2", b"tty=1:1").replace(b"deliver []", b"deliver [9, 2]")
    compare("only early release", fixed, right)
    print("Mutation caught, delivery [9, 2] became [], control [] unchanged")


def check(engine, n, work, exhaustive):
    logs = list(cases(n, exhaustive))
    data = encode(logs)
    golden = work / "expected.txt"
    golden.write_bytes(expected(logs))
    answer = golden.read_bytes()
    rust = work / "rust"
    run(["rustc", "--edition=2021", HERE / "model.rs", "-o", rust])
    compare("Rust", run([rust], data), answer)
    command = [V, "run", HERE / "main.vva", *FLAGS, "--engine", engine,
               "--grant", "input", "--grant", "out"]
    print(f"Checking {len(logs)} logs ({len(data)} input bytes)", flush=True)
    compare(engine, run(command, data, timeout=1500 if exhaustive else 150), answer)
    print(f"All {sum(map(len, logs))} event prefixes match", flush=True)
    if n >= 4:
        mutation(command, work)
    if n >= 9:
        cuts = (HERE / "fixtures/09.log").read_text().splitlines()
        audit = [V, "run", HERE / "audit.vva", *FLAGS, "--engine", engine, "--grant", "out"]
        compare("all eight cuts", run(audit), expected([cuts]) * 8)
        print("16 proposal refusals and retries, 8 partitions, persistence, explanations, receipts")
    if n >= 11:
        fast = work / "speed"
        run(["rustc", "-O", "--edition=2021", HERE / "speed.rs", "-o", fast])
        timer = [V, "run", HERE / "speed.vva", *FLAGS, "--engine", engine,
                 "--grant", "out", "--grant", "clock"]
        timings.check(run(timer), run([fast]), engine)
    if n >= 12:
        import mistakes
        mistakes.check(engine, work, V, FLAGS, run)
    if n >= 13:
        from threads import run_matrix
        run_matrix(engine, work, V, FLAGS, HERE, rust, run, compare, encode)
    print(f"PASS {engine} through {n}, Rust + Python, {len(logs)} logs, "
          f"{sum(map(len, logs))} events, {len(answer)} bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 14), required=True)
    parser.add_argument("--exhaustive", action="store_true", help="add all 1296 histories")
    options = parser.parse_args()
    TARGET.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=TARGET) as tmp:
        check(options.engine, options.through, Path(tmp), options.exhaustive)
