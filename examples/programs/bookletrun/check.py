"""Compare complete batches. Run from the repository root."""
import argparse
import os
from pathlib import Path
import subprocess
import time
import oracle
import speed
import ownership
import parallel
import shutil

HERE = Path(__file__).resolve().parent
FIX = HERE / "fixtures"
WORK = Path("target/bookletrun")
V = Path(os.environ["VALVALIA_COMPILER"]).resolve()
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]
GRANTS = ["--grant", "input", "--grant", "out"]


def run(cmd, data=b""):
    r = subprocess.run(cmd, input=data, stdout=subprocess.PIPE, timeout=180)
    r.check_returncode()
    return r.stdout


def compare(label, expected, got):
    if got != expected:
        (WORK / "expected").write_bytes(expected)
        (WORK / "actual").write_bytes(got)
        a, b = expected.splitlines(), got.splitlines()
        i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
        raise AssertionError(f"{label} row {i+1} expected {a[i:i+1]} got {b[i:i+1]}")


def mutant(cmd):
    scratch = WORK / "wrong"
    scratch.mkdir(exist_ok=True)
    for path in HERE.glob("*.vva"):
        shutil.copyfile(path, scratch / path.name)
    src = scratch / "printer.vva"
    text = src.read_text()
    line = "let pair = backs[position].pair;"
    assert text.count(line) == 1
    src.write_text(text.replace(line, "let pair = backs[backs.len() - 1 - position].pair;"))
    got = run([*cmd[:2], scratch / "main.vva", *cmd[3:]], (FIX / "duplex.in").read_bytes())
    expected = (FIX / "duplex.out").read_bytes()
    bad = expected.replace(b"ok 2 1 1 2 B 4 5\nok 1 1 1 1 B 2 7",
                           b"ok 2 1 1 2 B 2 7\nok 1 1 1 1 B 4 5")
    before, end = bad.rsplit(b"read", 1)
    bad = before + b"read 1 1 4 3 2 7 6 5 8\nreject fold\n"
    assert got != expected
    compare("exact mutation", bad, got)
    print("tray 1 unchanged, tray 2 rejected 1 4 3 2 7 6 5 8 instead of 1 2 3 4 5 6 7 8")


def check(engine, stage, suite):
    start = time.monotonic()
    WORK.mkdir(parents=True, exist_ok=True)
    cmd = [V, "run", HERE / "main.vva", *FLAGS, "--engine", engine, *GRANTS]
    if suite.startswith("threads-") or suite == "sample" or (stage >= 13 and suite == "all"):
        if stage < 13:
            raise ValueError("parallel checks start at stage 13")
        count = parallel.check(suite, cmd, WORK, run, compare)
        print(f"{engine} through {stage} {suite} complete {count} parallel checks")
        if suite != "all":
            return
    if suite == "ownership" or (stage >= 12 and suite == "all"):
        if stage < 12:
            raise ValueError("ownership starts at stage 12")
        count = ownership.check(engine, V, FLAGS, WORK)
        print(f"{engine} through {stage} {suite} complete {count}/12 ownership cases")
        if suite == "ownership":
            return
    if suite.startswith("speed-") or (stage >= 11 and suite == "all"):
        if stage < 11:
            raise ValueError("speed starts at stage 11")
        done = speed.check(engine, suite, cmd, run, compare, HERE, WORK)
        print(f"{engine} through {stage} {suite} complete {done}/{done} speed cases")
        if suite.startswith("speed-"):
            return
    rust = WORK / "reference"
    run(["rustc", "--edition=2021", "-O", HERE / "reference.rs", "-o", rust])
    jobs = (FIX / "job.in").read_bytes()
    headers = (FIX / "job.out").read_bytes()
    data = jobs
    expected = b""
    for line, header in zip(jobs.splitlines(), headers.splitlines(), strict=True):
        if header.startswith(b"job") and line.startswith(b"plan"):
            expected += oracle.model(list(map(int, line.split()[1:])))[0].encode()
        else:
            expected += header + b"\n"
    compare("Rust jobs", expected, run([rust], jobs))
    expected = expected.replace(b"job 15 replay 256 4 16 3 256\n",
                                oracle.model([15, 256, 4, 16, 3], [])[0].encode())
    if stage >= 2:
        batch, result = oracle.boundaries()
        data += batch
        expected += result
    if stage >= 3:
        batch, result = oracle.folds()
        data += batch
        expected += result
    if stage >= 4:
        data += (FIX / "duplex.in").read_bytes()
        expected += (FIX / "duplex.out").read_bytes()
    if stage >= 5:
        batch, result = oracle.prefixes()
        data += batch
        expected += result
    if stage >= 6:
        batch, result = oracle.jams()
        data += batch
        expected += result
    if stage >= 7:
        batch, result = oracle.cancels()
        data += batch
        expected += result
    if stage >= 9:
        batch, result = oracle.workers()
        data += batch
        expected += result
    if stage >= 10:
        batch, result = oracle.deliveries()
        data += batch
        expected += result
    if suite == "one" or suite.startswith("two"):
        if stage < 4:
            raise ValueError("matrix starts at stage 4")
        pages = {"two-odd": range(1, 33, 2), "two-even": range(2, 33, 2)}
        data, expected = oracle.plans((1 if suite == "one" else 2,),
                                      pages.get(suite, range(1, 33)))
        compare("Rust plans", expected, run([rust], data))
    elif suite in ("all", "jobs") and stage >= 4:
        batch, result = oracle.plans()
        compare("Rust plans", result, run([rust], batch))
        data += batch
        expected += result
    compare(engine, expected, run(cmd, data))
    if stage >= 8 and suite in ("core", "all", "jobs"):
        malformed = (FIX / "errors.in").read_bytes()
        errors = (FIX / "errors.out").read_bytes()
        compare("bad records", errors, run(cmd, malformed))
        print(f"located errors {len(errors.splitlines())}/{len(malformed.splitlines())}")
    if stage >= 4 and suite in ("core", "all", "jobs"):
        mutant(cmd)
    n = len(data.splitlines())
    print(f"{engine} through {stage} {suite} complete {n}/{n} jobs, {len(expected)} bytes, "
          f"{time.monotonic()-start:.3f}s")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("engine", choices=["interpreter", "native"])
    p.add_argument("--through", type=int, required=True, choices=range(1, 14))
    p.add_argument("--suite", default="all", choices=[
        "all", "jobs", "sample",
        *[f"threads-{n}" for n in parallel.GRANTS],
        *[f"threads-{n}-{g}" for n in parallel.GRANTS for g in parallel.GROUPS],
        "one", "two", "two-odd", "two-even", "core", "ownership", "speed-small", "speed-large",
        *[f"speed-{tag}-{kind}{policy}" for tag in ("small", "large")
          for kind in ("clean", "fifth") for policy in ("", "-retain", "-rebuild")]])
    args = p.parse_args()
    check(args.engine, args.through, args.suite)
