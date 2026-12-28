"""Run one engine on a batch and compare every line with the Rust model."""
import argparse
import os
from pathlib import Path
import subprocess
from replay import verify

HERE = Path(__file__).resolve().parent
WORK = HERE.parents[2] / "target" / "panegrid"

def run(args, data=b""):
    p = subprocess.run(args, input=data, stdout=subprocess.PIPE, timeout=45)
    if p.returncode:
        raise SystemExit(p.returncode)
    return p.stdout

def check(engine, stage):
    WORK.mkdir(parents=True, exist_ok=True)
    run(["rustc", "--edition=2021", HERE/"reference.rs", "-o", WORK/"reference"])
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
    expected = run([WORK/"reference"], data)
    (WORK/"expected").write_bytes(expected)
    cmd = [os.environ["VALVALIA_COMPILER"], "run", HERE/"main.vva",
           "--engine", engine, "--grant", "input", "--grant", "out"]
    actual = run(cmd, data)
    (WORK/"actual").write_bytes(actual)
    if stage >= 8:
        verify(scenes, actual)
    if actual != expected or not expected:
        for i, (a, b) in enumerate(zip(actual.splitlines(), expected.splitlines()), 1):
            if a != b:
                raise SystemExit(f"line {i} got {a[:160]!r} expected {b[:160]!r}")
        raise SystemExit(f"length {len(actual)} expected {len(expected)}")
    print(engine, "complete", stage, "of", stage, len(expected.splitlines()), "records")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True, choices=range(1, 11))
    args = parser.parse_args()
    check(args.engine, args.through)
