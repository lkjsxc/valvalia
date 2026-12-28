"""Run one engine on a batch and compare every line with the Rust model."""
import argparse
import os
from pathlib import Path
import subprocess
from replay import verify
from speed import workload

HERE = Path(__file__).resolve().parent
WORK = HERE.parents[2] / "target" / "panegrid"

def run(args, data=b"", timeout=45):
    p = subprocess.run(args, input=data, stdout=subprocess.PIPE, timeout=timeout)
    if p.returncode:
        raise SystemExit(p.returncode)
    return p.stdout

def check(engine, stage, part):
    WORK.mkdir(parents=True, exist_ok=True)
    run(["rustc", "--edition=2021", HERE/"reference.rs", "-o", WORK/"reference"])
    cmd = [os.environ["VALVALIA_COMPILER"], "run", HERE/"main.vva",
           "--engine", engine, "--grant", "input", "--grant", "out"]
    if part in ("all", "fixtures", "sparse", "scroll", "move"):
        compare(engine, stage, part, cmd)
    if stage >= 12 and part in ("all", "loans"):
        import verdicts
        verdicts.compare(HERE, WORK)
    if stage >= 13 and part in ("all", "paired"):
        import paired
        paired.compare(HERE, WORK, cmd, run)
    print(engine, part, "complete through", stage)


def fixtures(stage):
    scenes = b""
    data = (HERE/"fixtures/cells.log").read_bytes()
    if stage >= 2:
        for line in (HERE/"fixtures/bytes.hex").read_text().splitlines():
            raw = bytes.fromhex(line)
            for cut in range(len(raw)+1):
                data += ("4 %d " % cut + " ".join(map(str, raw)) + "\n").encode()
    if stage >= 3:
        data += (HERE/"fixtures/wide.log").read_bytes()
    if stage >= 4:
        data += (HERE/"fixtures/history.log").read_bytes()
    if stage >= 5:
        data += (HERE/"fixtures/stack.log").read_bytes()
    if stage >= 6:
        data += (HERE/"fixtures/resize.log").read_bytes()
    if stage >= 7:
        data += (HERE/"fixtures/dirty.log").read_bytes()
    if stage >= 8:
        scenes = (HERE/"fixtures/runs.log").read_bytes()
        data += scenes
    if stage >= 9:
        data += (HERE/"fixtures/output.log").read_bytes()
    if stage >= 10:
        extra = (HERE/"fixtures/retry.log").read_bytes() + (HERE/"fixtures/style.log").read_bytes()
        data += extra
        scenes += extra
    if stage >= 13:
        data += (HERE/"fixtures/stream.log").read_bytes()
        data += (HERE/"fixtures/edges.log").read_bytes()
        data += (HERE/"fixtures/window.log").read_bytes()
    return data, scenes


def compare(engine, stage, part, cmd):
    if part in ("all", "fixtures"):
        data, scenes = fixtures(stage)
    else:
        data, scenes = b"", b""
    paths = []
    if stage >= 11 and part != "fixtures":
        paths = ["sparse", "scroll", "move"] if part == "all" else [part]
        cases = b"".join(workload(path, 120) for path in paths)
        data += cases
        scenes += cases
    expected = run([WORK/"reference"], data)
    (WORK/"expected").write_bytes(expected)
    if paths:
        actual = benchmark(engine, cmd, data, paths)
    else:
        actual = run(cmd, data)
    (WORK/"actual").write_bytes(actual)
    if stage >= 8:
        verify(scenes, actual)
    if actual != expected or not expected:
        for i, (a, b) in enumerate(zip(actual.splitlines(), expected.splitlines()), 1):
            if a != b:
                raise SystemExit(f"line {i} got {a[:160]!r} expected {b[:160]!r}")
        raise SystemExit(f"length {len(actual)} expected {len(expected)}")
    print(engine, len(expected.splitlines()), "records matched")


def benchmark(engine, cmd, data, paths):
    result = run(cmd + ["--entry", "timed", "--grant", "clock"], data, timeout=180)
    elapsed = [int(row[2:]) for row in result.splitlines() if row.startswith(b"T ")]
    intervals = elapsed[-len(paths):]
    assert len(intervals) == len(paths) and min(intervals) > 0
    print(engine, "120 frames/path,", "/".join(paths), "ns", *intervals)
    return b"".join(row for row in result.splitlines(True) if not row.startswith(b"T "))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True, choices=range(1, 14))
    parts = {"all": 1, "fixtures": 1, "sparse": 11, "scroll": 11, "move": 11,
             "loans": 12, "paired": 13}
    parser.add_argument("--part", default="all", choices=parts)
    args = parser.parse_args()
    if args.through < parts[args.part]:
        parser.error("part starts after selected stage")
    check(args.engine, args.through, args.part)
