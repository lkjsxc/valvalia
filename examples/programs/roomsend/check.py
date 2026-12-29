"""Cumulative checks from the repository root. One compilation per request batch."""
from oracle import Track, frames, stereo, gather, mono, sheet
import argparse
import difflib
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
V = Path(os.environ["VALVALIA_COMPILER"]).resolve()
LIB = V.parent / "library"
FLAGS = ["--no-store", "--library-dir", LIB]


def process(cmd, data=b""):
    p = subprocess.run(cmd, input=data, stdout=subprocess.PIPE, timeout=48, cwd=ROOT)
    p.check_returncode()
    return p.stdout


def equal(label, got, want):
    if got != want:
        diff = difflib.unified_diff(want.decode().splitlines(), got.decode().splitlines(),
                                    "expected", label, n=2)
        raise AssertionError("\n".join(diff)[:1400])


def records():
    yield (HERE / "fixtures/click.mix").read_text(), (
        "rate 8000\nfilter direct [256]\nfilter echo [0, -128]\n"
        "track click 3 1 0 [-32768, 0, 32767]\ntrack empty 4095 0 1 []\nend\n")
    yield "inspect", "rate 8000\nend\n"
    base = "inspect\nfilter f 256\n"
    for line, why in [
        ("track x 0 f", "initial"), ("track x 0 g f", "left"), ("track x 0 f g", "right"),
        ("filter f 0", "duplicate-filter"), ("filter x -257", "tap"), ("filter x 257", "tap"),
        ("track x -1 f f", "start"), ("track x 4096 f f", "start"),
        ("track x 4095 f f 1 0", "length"), ("filter x", "taps"),
        ("track x 0 f f -32769", "sample"), ("track x 0 f f 32768", "sample"),
        ("track x 0 f f abc", "sample"), ("filter a! 1", "name"),
        ("filter x" + " 0" * 65, "taps"), ("track x 0 f f" + " 0" * 1025, "samples"),
        ("unknown", "record"),
    ]:
        yield base + line, f"error 3 {why}\n"
    yield base + "track x 3 f f\ntrack x 0 f f", "error 4 duplicate-track\n"
    yield base + "\n".join(f"track t{i} 0 f f" for i in range(9)), "error 11 tracks\n"
    yield base + "\n".join(f"filter t{i} 1" for i in range(32)), "error 34 filters\n"
    yield "inspect\nfilter d 1 0\ntrack t 4095 d d 0", "error 3 length\n"
    yield "bad", "error 1 command\n"


def cases(stage):
    yield from records()
    if stage >= 2:
        for taps in [[256], [0, 256], [-256], [0], [127], [128, -129, 0]]:
            filters = {"a": taps, "b": [1, -255]}
            tracks = [Track("x", 1, "a", "b", [-32768, 1, -1, 0, 32767])]
            for side, name in enumerate("LR"):
                yield f"mono {name}\n" + sheet(filters, tracks), mono(gather(filters, tracks, side))
        yield "mono L", "error 1 one-track\n"


    if stage >= 3:
        for a, b in [([256], [1, -2, 3]), ([0, -256], [128]), ([0], [0])]:
            filters = {"a": a, "b": b}
            tracks = [Track("x", 2, "a", "b", [-32768, 0, 32767, 1])]
            text = sheet(filters, tracks)
            for c, name in enumerate("LR"):
                yield f"mono {name}\n" + text, mono(gather(filters, tracks, c))
            yield "stereo\n" + text, stereo(frames(filters, tracks))


    if stage >= 4:
        filters = {"a": [256], "b": [128], "n": [-256], "z": [0]}
        tracks = [Track("x", 1, "a", "b", [32000, 1, 32000, -32000, 1]),
                  Track("y", 1, "a", "b", [32000, 1, 32000, -32000, 0]),
                  Track("z", 1, "n", "z", [32000, 0, 0, 0, 0]),
                  Track("w", 4, "z", "a", [-32768, 32767])]
        answer = stereo(frames(filters, tracks))
        assert "8192000 8192000 32000 32000" in answer
        assert "512 256 2 1" in answer and "clips 2 1" in answer
        for order in [tracks, tracks[::-1], tracks[1:] + tracks[:1]]:
            yield "mix\n" + sheet(filters, order), answer
        yield "stereo\n" + sheet(filters, tracks), "error 1 one-track\n"


def batch(rows):
    source = "\n---\n".join(x for x, _ in rows).encode()
    assert len(source) <= 131072
    return source, "".join(y for _, y in rows).encode()


def verify(engine, stage, tmp):
    rust = tmp / "reference"
    process(["rustc", "--edition=2021", HERE / "reference.rs", "-O", "-o", rust])
    rows = list(cases(stage))
    data, expected = batch(rows)
    equal("Rust", process([rust], data), expected)
    cmd = [V, "run", HERE / "main.vva", *FLAGS, "--engine", engine,
           "--grant", "input", "--grant", "out"]
    equal(engine, process(cmd, data), expected)
    print(f"{engine} + Rust through {stage} complete {len(rows)}/{len(rows)} requests "
          f"{len(expected)} bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 5), required=True)
    args = parser.parse_args()
    (ROOT / "target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "target") as scratch:
        try:
            verify(args.engine, args.through, Path(scratch))
        except Exception as exc:
            print(f"{args.engine} through {args.through} failed {exc}", file=sys.stderr)
            raise
