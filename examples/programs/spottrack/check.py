"""Compare complete reports, in batches, on one engine per invocation."""
import argparse
import os
from pathlib import Path
import subprocess
import oracle

HERE = Path(__file__).resolve().parent
WORK = HERE.parents[2] / "target" / "spottrack"
COMPILER = Path(os.environ["VALVALIA_COMPILER"]).resolve()
FLAGS = ["--no-store", "--library-dir", COMPILER.parent / "library"]
GRANTS = ["--grant", "input", "--grant", "out"]


def cases(stage):
    if stage >= 3:
        yield from oracle.edges()
    if stage >= 2:
        yield from oracle.predictions()
    yield from zip((HERE / "frames.txt").read_text().splitlines(),
                   (HERE / "frames.out").read_text().split(".\n")[:-1], strict=True)
    yield "frames|" + "|".join(map(str, range(33))), "error 33 1 limit\n"


def run(argv, data=b"", deadline=240):
    result = subprocess.run(argv, input=data, stdout=subprocess.PIPE, timeout=deadline)
    if result.returncode:
        raise SystemExit(f"{argv[0]} exited {result.returncode}")
    return result.stdout


def compare(label, actual, expected, records):
    (WORK / label).write_bytes(actual)
    if actual != expected:
        rows = actual.decode().split(".\n")
        for i, (line, want) in enumerate(records):
            if rows[i:i+1] != [want]:
                raise SystemExit(f"{label} case {i} {line}\nexpected {want!r}\ngot {rows[i:i+1]!r}")
        raise SystemExit(f"{label} trailing output or bad terminator")


def check(engine, stage):
    WORK.mkdir(parents=True, exist_ok=True)
    records = list(cases(stage))
    data = "".join(line + "\n" for line, _ in records).encode()
    expected = "".join(want + ".\n" for _, want in records).encode()
    (WORK / "input").write_bytes(data)
    (WORK / "expected").write_bytes(expected)
    rust = WORK / "reference"
    run(["rustc", "--edition=2021", "-O", HERE / "reference.rs", "-o", rust])
    compare("rust", run([rust], data), expected, records)
    cmd = [COMPILER, "run", HERE / "main.vva", *FLAGS, "--engine", engine, *GRANTS]
    compare(engine, run(cmd, data), expected, records)
    print(f"PASS {engine} through {stage}, {len(records)} reports match Python fixtures and Rust")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["native", "interpreter"])
    parser.add_argument("--through", type=int, choices=range(1, 4), required=True)
    args = parser.parse_args()
    check(args.engine, args.through)
