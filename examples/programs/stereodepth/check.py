"""Compare a complete batch with independently written expected bytes."""
import argparse
import os
from pathlib import Path
import subprocess

import concurrency
import delivery
import loans
import timings
import oracle

HERE = Path(__file__).resolve().parent
WORK = HERE.parents[2] / "target" / "stereodepth"
V = Path(os.environ["VALVALIA_COMPILER"]).resolve()
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]


def run(argv, data=b"", timeout=480):
    proc = subprocess.run(argv, input=data, capture_output=True, timeout=timeout)
    if proc.returncode:
        raise RuntimeError(f"{argv} exit {proc.returncode}\n{proc.stderr.decode()[:1600]}")
    return proc.stdout


def extremes():
    # No need to enumerate a full 4,096-pixel graph for a request that
    # only exercises input limits, geometry and one remaining-length probe.
    header = '3 9 256 16 7 7 999999999 0 14 7'
    request = (header + ' 0 255'*4096).ljust(65536)
    yield request, ''.join(f'{i} {8-i} {8-i}\n' for i in range(9))
    # Query the largest window over contrasting extremes.
    p = oracle.Scene(15, 15, 0, 7, 999999999, [255]*225, [0]*225)
    yield p.query(4, 0, 7, 7)
    p = oracle.textured(32, 1, 31, 0)
    yield p.query(4, 1, 0, 0)


def cases(stage):
    f = HERE / "fixtures"
    yield (f / "pair.txt").read_text().strip(), (f / "pair.out").read_text()[:-2]
    yield " 1 0  1 1 0 0 123 255 0 ", "pair 0 1 1 0 0 123\nL [255]\nR [0]\n"
    for line, fault in [
        ("", "1 missing"), ("14", "1 mode"), ("1 x", "2 number"),
        ("1 1000000000", "2 number"), ("1 2 0", "3 width"),
        ("1 2 257", "3 width"), ("1 2 1 0", "4 height"),
        ("1 2 100 100", "4 pixels"), ("1 2 2 1 2", "5 shift"),
        ("1 2 64 64 8", "5 cells"), ("1 2 33 2 32", "5 shift"),
        ("1 2 2 2 1 1", "6 radius"), ("1 2 17 17 0 8", "6 radius"),
        ("1 2 1 1 0 0 0", "7 margin"), ("1 2 1 1 0 0 1 -1", "8 number"),
        ("1 2 1 1 0 0 1 0 256", "9 sample"), ("1 2 1 1 0 0 1 0", "9 missing"),
        ("1 2 1 1 0 0 1 0 0 0", "10 extra"), (" " * 65537, "0 bytes")
    ]:
        yield line, f"error {fault}\n"
    if stage >= 2:
        yield from oracle.points(2)
        yield "2 1 2 1 1 0 5 2", "error 8 direction\n"
        yield "2 1 2 1 1 0 5 1 2", "error 9 x\n"
        yield "2 1 2 1 1 0 5 0 0 1", "error 10 y\n"
    if stage >= 3:
        yield from oracle.points(3)
    if stage >= 4:
        for p in (oracle.textured(), oracle.textured(6, 5, 5, 2),
                  oracle.Scene(4, 1, 3, 0, 1, [0]*4, [255]*4)):
            for side in range(2):
                for x in range(p.w):
                    yield p.query(4, side, x, p.h//2)
    if stage >= 5:
        for p in oracle.scenes():
            yield p.request(5), p.winners(p.graph())
    if stage >= 6:
        for p in oracle.scenes():
            yield p.request(6), p.mutual(p.graph())
        tiny = list(oracle.tiny())
        if len(tiny) != 1458:
            raise ValueError("tiny census")
        for p in tiny:
            yield p.request(6), p.mutual(p.graph())
    if stage >= 7:
        for p in [*oracle.scenes(), oracle.textured(8, 9, 7, 2),
                  oracle.textured(7, 8, 6, 1), oracle.textured(4, 4, 3, 0),
                  oracle.Scene(5, 6, 3, 1, 1, [0]*30, [255]*30)]:
            yield p.request(7), p.report(p.graph())
    if stage >= 8:
        yield from oracle.streams()
    if stage >= 9:
        yield from oracle.split_cases()
    if stage >= 10:
        yield from oracle.retries()
    if stage >= 11:
        yield from timings.cases()
    if stage >= 13:
        yield from extremes()
        yield "12", "error 1 mode\n"
        yield from (oracle.retry_case(*args, mode=13, reverse=1)
                    for args in list(concurrency.trials())[:4])


def compare(label, result, expected):
    (WORK / label).write_bytes(result)
    if result != expected:
        rows = result.split(b".\n")
        wanted = expected.split(b".\n")
        i = next(i for i in range(max(len(rows), len(wanted))) if rows[i:i+1] != wanted[i:i+1])
        raise ValueError(f"{label} case {i}, got {str(rows[i:i+1])[:500]}, expected {str(wanted[i:i+1])[:500]}")


def mutation(command, engine):
    # Use the same fixture and byte oracle. Remove the collision assertion in
    # the scratch copy so a duplicated target is visible instead of trapping.
    import shutil
    from tempfile import TemporaryDirectory
    fixture = HERE / "fixtures"
    data = (fixture / "reverse.txt").read_bytes()
    expected = (fixture / "reverse.out").read_bytes()
    pair = list(oracle.scenes())[-2:]
    if data != "".join(p.request(6)+"\n" for p in pair).encode():
        raise ValueError("reverse input drift")
    if expected != "".join(p.mutual(p.graph())+".\n" for p in pair).encode():
        raise ValueError("reverse oracle drift")
    compare("correct", run(command, data), expected)
    with TemporaryDirectory(dir=WORK) as d:
        for src in HERE.glob("*.vva"):
            shutil.copy(src, d)
        path = Path(d) / "mutual.vva"
        src = path.read_text()
        start = src.index("            assert!(x >= d);")
        end = src.index("\n        }", start)
        src = src[:start] + "            Answer::Shift(d)" + src[end:]
        path.write_text(src.replace("assert!(!used[x - d]);", ""))
        wrong = run([*command[:2], Path(d) / "main.vva", *command[3:]], data)
    observed = b"row 0 0 1 0\ncounts 0 0 0 0 3\nhist [2, 1]\n.\n" + expected.split(b".\n", 1)[1]
    if wrong == expected or wrong != observed:
        raise ValueError(f"wrong control did not fail as intended {wrong!r}")
    print(f"{engine} reverse expected=2 completed=2 original passed, forward-only rejected: D -> 1 at (1,0), identical control unchanged", flush=True)


def check(engine, stage):
    WORK.mkdir(parents=True, exist_ok=True)
    batch = list(cases(stage))
    total = len(batch)
    done = 0
    try:
        if not total:
            raise ValueError("no cases")
        data = "".join(line + "\n" for line, _ in batch).encode()
        expected = "".join(reply + ".\n" for _, reply in batch).encode()
        (WORK / "input").write_bytes(data)
        (WORK / "expected").write_bytes(expected)
        rust = WORK / "reference"
        run(["rustc", "--edition=2021", "-O", HERE / "model.rs", "-o", rust])
        command = [V, "run", HERE / "main.vva", *FLAGS, "--engine", engine,
                   "--grant", "input", "--grant", "out"]
        compare("rust", run([rust], data), expected)
        compare(engine, run(command, data), expected)
        if stage >= 6:
            mutation(command, engine)
        if stage >= 11:
            profile = [*command[:2], HERE / "profile.vva", *command[3:]]
            timings.benchmark(run, profile, engine, rust, WORK)
            kernel = [V, "run", HERE / "fixtures/kernel.vva", *FLAGS, "--engine", engine,
                      "--grant", "clock", "--grant", "out"]
            value, ns = map(int, run(kernel).split())
            a = [(i*37)%256 for i in range(64)]
            wanted = sum(abs(a[i+k%3]-a[i+1]) for k in range(1000)
                         for i in range(40) if i%8 < 5)
            if value != wanted or ns <= 0:
                raise ValueError("reduced kernel result")
            print(f"kernel expected=1 completed=1 value={value} ns={ns}")
        if stage >= 12:
            loans.check(run, HERE, WORK, V, FLAGS, engine)
        if stage >= 13:
            concurrency.check(run, compare, HERE, WORK, V, FLAGS, engine, rust)
            delivery.check(run, compare, HERE, V, FLAGS, engine, rust)
        done = total
    except Exception as e:
        print(f"failed {engine} through={stage} expected={total} completed={done} results={done} reason={e}")
        raise
    print(f"complete {engine} through={stage} expected={total} completed={done} results={done} Rust and Python agree, missing=0")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=("interpreter", "native"))
    parser.add_argument("--through", type=int, choices=range(1, 14), required=True)
    args = parser.parse_args()
    check(args.engine, args.through)
