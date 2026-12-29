"""Generate invented captures and compare every output byte with written answers."""
import oracle
import threadcheck
import argparse
import fcntl
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
TMP = ROOT / "target" / "serialscope"
COMPILER = Path(os.environ["VALVALIA_COMPILER"]).resolve()
FLAGS = ["--no-store", "--library-dir", COMPILER.parent / "library"]
GRANTS = ["--grant", "input", "--grant", "out"]


def number(rows):
    return "".join(f"@{i}\n{row}" for i, row in enumerate(rows, 1))


def captures():
    path = HERE / "fixtures" / "intervals.txt"
    assert len(path.read_text().splitlines()) == 4
    yield path.read_text(), path.with_suffix(".out").read_text()
    errors = [
        ("runs 3 7 0 |", "0 0 sections"),
        ("runs 3 7 ||", "0 0 header"),
        ("runs -1 7 0 ||", "0 2 number"),
        ("runs 4 4 0 ||", "0 3 thresholds"),
        ("runs 7 4 0 ||", "0 3 thresholds"),
        ("runs 4 1024 0 ||", "0 3 thresholds"),
        ("runs 3 7 -1 ||", "0 4 number"),
        ("runs 3 7 32769 ||", "0 4 delay"),
        ("runs 3 7 0 E6 ||", "0 5 preset"),
        ("runs 3 7 0 | 0 1 |", "1 1 length"),
        ("runs 3 7 0 | 3 5 32766 8 |", "1 3 length"),
        ("runs 3 7 0 || 1 1024", "2 2 level"),
        ("runs 3 7 0 || 1 0 1", "2 4 missing"),
        ("runs 3 7 0 | 999999999999999999999 0 |", "1 1 number"),
        ("runs 3 7 0 ||" + " 1 3" * 129, "2 257 runs"),
        ("runs 3 7 0 ||" + " " * 8192, "0 0 line"),
        ("bad 3 7 0 ||", "0 1 command"),
    ]
    yield "".join(f"{line}\n" for line, _ in errors), number(
        f"error {error}\n" for _, error in errors)


def run(args, data=b"", deadline=900):
    p = subprocess.run(args, input=data, capture_output=True, timeout=deadline, cwd=ROOT)
    if p.returncode:
        raise RuntimeError(f"{args} exit {p.returncode}\n{p.stderr.decode()[:3000]}")
    return p.stdout


def compare(label, got, want):
    if got != want:
        (TMP / "actual").write_bytes(got)
        i = next((i for i, (a,b) in enumerate(zip(got, want)) if a != b),
                 min(len(got), len(want)))
        raise AssertionError(f"{label} byte {i}: got {got[i:i+100]!r}, expected {want[i:i+100]!r}")


def cases(stage):
    yield from captures()
    if stage >= 2:
        yield from oracle.levels()
    if stage >= 3:
        yield from oracle.sampling()
    if stage >= 4:
        yield from oracle.starts()
    if stage >= 5:
        yield from oracle.frames()
    if stage >= 6:
        yield from oracle.echoes()
    if stage >= 7:
        yield from oracle.proofs()
    if stage >= 8:
        yield from oracle.traces()
    if stage >= 9:
        yield from oracle.cuts()
    if stage >= 10:
        yield from oracle.retries()
    if stage >= 11:
        yield from oracle.speeds()
    if stage >= 13:
        for name, generator in (("team", oracle.teams), ("review", oracle.reviews)):
            examples = (HERE / "fixtures" / (name + ".txt")).read_text().splitlines()
            inputs = list(generator())
            assert examples and set(examples) <= {s.rstrip() for s, _ in inputs}
            yield from inputs


def check(engine, stage):
    TMP.mkdir(parents=True, exist_ok=True)
    lock = (TMP / "active").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX)
    data, expected = [], []
    for source, result in cases(stage):
        lines = source.splitlines()
        answers = result.split("@")[1:]
        if not lines or len(lines) != len(answers):
            raise AssertionError("empty or incomplete oracle")
        for i, answer in enumerate(answers, 1):
            key, body = answer.split("\n", 1)
            assert key == str(i)
            expected.append(body)
        data.extend(lines)
    count = len(data)
    assert count > 0
    raw = ("\n".join(data) + "\n").encode()
    want = number(expected).encode()
    (TMP / "input").write_bytes(raw)
    (TMP / "expected").write_bytes(want)
    timed = (42 if engine == "interpreter" else 82) if stage >= 11 else 0
    twins = 24 if stage >= 12 else 0
    teams = threadcheck.expected(engine) if stage >= 13 else 0
    total = count + timed + twins + teams
    print(f"{engine} through {stage} expected={total}", flush=True)
    run(["rustc", "--edition=2021", HERE / "model.rs", "-O", "-o", TMP / "rust"])
    compare("Rust", run([TMP / "rust"], raw), want)
    command = [COMPILER, "run", HERE / "main.vva", *FLAGS, "--engine", engine, *GRANTS]
    compare(engine, run(command, raw), want)
    if twins:
        from mistakes import exercise
        checked = exercise(engine, COMPILER, FLAGS, TMP)
        assert checked == twins
    if timed:
        from timing import measurement
        n = measurement(engine, run, compare, COMPILER, FLAGS, GRANTS, HERE, TMP)
        assert n == timed
    if teams:
        n = threadcheck.exercise(engine, run, compare, number, COMPILER, FLAGS, GRANTS, HERE, TMP)
        assert n == teams
    print(f"{engine} through {stage} expected={total} completed={total} results={total} "
          f"missing=0 Rust=match bytes={len(want)} complete")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True, choices=range(1, 14))
    args = parser.parse_args()
    try:
        check(args.engine, args.through)
    except Exception as e:
        print(f"{args.engine} through {args.through} failed: {e}", file=sys.stderr)
        sys.exit(1)
