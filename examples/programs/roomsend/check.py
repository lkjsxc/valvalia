"""Cumulative checks from the repository root. One compilation per request batch."""
from oracle import Track, decode, wav, frames, stereo, gather, mono, sheet
import speed
import mistakes
import joined
import argparse
import shutil
import itertools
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
    p = subprocess.run(cmd, input=data, stdout=subprocess.PIPE, timeout=240, cwd=ROOT)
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

    if stage >= 5:
        yield echo()
        for a, b, at in itertools.product([-256, 0, 256], [-256, 0, 256], [1, 2]):
            filters = {"a": [a, b], "b": [b, a], "c": [0]}
            tracks = [Track("x", 0, "a", "c", [-32768, 7, 2], [(at, 1, "a"), (at, 0, "b")])]
            yield "mix\n" + sheet(filters, tracks), stereo(frames(filters, tracks))
        base = "mix\nfilter f 0 256\ntrack x 2 f f 1 0 2\n"
        for change, why in [("x 2 L f", "time"), ("x 5 L f", "time"), ("y 3 L f", "track"),
                            ("x 3 Z f", "side"), ("x 3 R a", "filter"), ("x", "change")]:
            yield base + "change " + change, "error 4 " + why + "\n"
        yield base + "change x 3 L f\nchange x 3 L f", "error 5 conflict\n"
        yield ("inspect\n" + base[4:] + "change x 4 R f\nchange x 3 L f",
               "rate 8000\nfilter f [0, 256]\ntrack x 2 0 0 [1, 0, 2]\n"
               "change x 3 L 0\nchange x 4 R 0\nend\n")

    if stage >= 6:
        for filters, tracks in tails():
            yield "mix\n" + sheet(filters, tracks), stereo(frames(filters, tracks))
        filters, tracks = next(tails())
        result = frames(filters, tracks)
        assert len(result) == 66 and result[63] == (9*256, 0) and result[64:] == [(0,0)]*2
        yield ("mix\nfilter a 0\nfilter d 1 2\ntrack t 4094 a a 0 0\nchange t 4095 R d",
               "error 4 length\n")

    if stage >= 7:
        filters, tracks = wrap()
        text = sheet(filters, tracks)
        answer = stereo(frames(filters, tracks))
        for cmd in ["mix", "ring 1", "ring 3", "ring 16", "ring 65"]:
            yield cmd + "\n" + text, answer
        for width in ["0", "257", "a"]:
            yield "ring " + width, "error 1 block\n"

    if stage >= 8:
        filters, tracks = wrap()
        for n in [1, 3, 16, 65]:
            yield f"borrow {n}\n" + sheet(filters, tracks), stereo(frames(filters, tracks))
        filters, tracks = next(tails())
        yield "borrow 3\n" + sheet(filters, tracks), stereo(frames(filters, tracks))
        yield (HERE / "fixtures/audit.mix").read_text(), (
            "table 0 1 [0, 1]\ntable 1 2 [1, 0]\ntable 2 3 [1, 2]\n"
            "released 3 nonzero 1\nsamples 0 copies 0 sums 128 bytes 1024 table 304\n"
            "0 -25600 0 -100\n0 0 0 0\n0 0 0 0\n25600 0 100 0\n0 0 0 0\nframes 5 clips 0 0\n")

    if stage >= 9:
        for filters, tracks in [workers(), next(tails()), ({}, [])]:
            for cmd in ["workers 3", "reverse 3"]:
                yield cmd + "\n" + sheet(filters, tracks), stereo(frames(filters, tracks))
        for probe, why in [("start", "start"), ("repeat", "repeat"), ("early", "early-end"),
                           ("length", "block-length"), ("missing", "missing"), ("retired", "retired")]:
            yield "probe " + probe, "error 0 " + why + "\n"

    if stage >= 10:
        for filters, tracks in [({}, []), workers(), next(tails()),
                                ({"i": [-256], "d": [256]},
                                 [Track("x", 0, "d", "i", [-32768, -1, 1])])]:
            yield "export\n" + sheet(filters, tracks), wav(frames(filters, tracks))
        yield (HERE / "fixtures/export.mix").read_text(), wav([(0, 25600), (25600, 0)])
        yield "export\nfilter f 256\ntrack x 0 f f 0 1\nchange x 1 L z", "error 4 filter\n"
        yield "export\nfilter f 0 1\ntrack x 4095 f f 0", "error 3 length\n"

    if stage >= 11:
        bank, tracks = speed.workload()
        summary = "".join(f"track n{i} input 512 output 543 products 32768\n" for i in range(4))
        summary += "mix 543 products 131072 full 1086 rings 512\n"
        yield "cost 32\n" + sheet(bank, tracks), summary + "rounds 17 replies 68 extra 320\n"
        a = {"e": [256]+[0]*62+[-256], "r": [1]*64}
        b = [Track("x", 63, "e", "r", [-32768, 0, 1], [(64, 1, "e")])]
        for cmd in ("mix", "ring 3"):
            yield cmd + "\n" + sheet(a, b), stereo(frames(a, b))


def workers():
    filters = {"d": [256], "i": [-256], "q": [128], "e": [0, 0, 0, 256, 0]}
    tracks = [Track("a", 0, "e", "d", [100, 0], [(1, 0, "q")]),
              Track("b", 3, "d", "q", [32767, 1]),
              Track("c", 3, "i", "q", [-32000, 1]),
              Track("d", 12, "e", "e", [0, 3]),
              Track("f", 16, "d", "d", [9, 0, 0])]
    return filters, tracks


def wrap():
    filters = {"d": [256], "s": [-1, 128, 0], "a": [-256] + [0]*62 + [255]}
    noise = [((i*17111 + 91) % 65536) - 32768 for i in range(74)]
    tracks = [Track("n", 2, "a", "s", noise,
                    [(3, 1, "a"), (4, 0, "d"), (6, 0, "s"), (64, 1, "d"), (70, 0, "a")]),
              Track("p", 61, "s", "d", [32767, 0, 1, -32768])]
    return filters, tracks


def tails():
    bank = {"long": [0]*61 + [256, 0, 0], "s": [256], "z": [0]}
    yield bank, [Track("early", 2, "long", "z", [9, 0, 1], [(3, 0, "s")])]
    yield bank, [Track("early", 0, "s", "z", [1]), Track("late", 18, "s", "long", [0])]
    yield bank, [Track("empty", 4095, "long", "long", [])]
    yield {}, []
    yield bank, [Track("x", 0, "long", "long", [0, 0, 0], [(1, 0, "s"), (2, 1, "s")])]


def echo():
    filters = {"old": [0, 256], "dry": [256], "off": [0]}
    tracks = [Track("clap", 0, "old", "dry", [100, 0], [(1, 0, "off")])]
    return (HERE / "fixtures/echo.mix").read_text(), stereo(frames(filters, tracks))


def mutant(engine, tmp, cmd):
    folder = tmp / "cleared"
    folder.mkdir()
    for path in HERE.glob("*.vva"):
        shutil.copy(path, folder)
    path = folder / "direct.vva"
    before = path.read_text()
    site = "                select(&mut active, change.right, response);"
    assert before.count(site) == 1
    path.write_text(before.replace(site, site + """
                let side = if change.right { 1usize } else { 0usize };
                for k in at..sums.len() { sums[k][side] = 0; }"""))
    data, expected = batch([echo()])
    good = process(cmd, data)
    equal(engine, good, expected)
    bad = process([folder / "main.vva" if p == HERE / "main.vva" else p for p in cmd], data)
    equal("mutated output", bad, b"0 25600 0 100\n0 0 0 0\nframes 2 clips 0 0\n")
    try:
        equal("cleared delays", bad, expected)
    except AssertionError as e:
        print(engine, "correct", good.decode(), "rejected mutant", e)
    else:
        raise AssertionError("mutant passed")


def batch(rows):
    source = "\n---\n".join(x for x, _ in rows).encode()
    assert len(source) <= 131072
    return source, "".join(y for _, y in rows).encode()


def verify_waves(rows, result):
    offset = 0
    for _, answer in rows:
        length = len(answer.encode())
        if answer.startswith("52494646"):
            decode(result[offset:offset+length], bytes.fromhex(answer))
        offset += length
    assert offset == len(result)


def verify_joined(engine, ir, tmp, rust):
    joined.paired(ir)
    rows = list(joined.requests(workers()))
    data, expected = batch(rows)
    shared, answer = batch([r for r in rows if not r[0].startswith("parallel trace ")])
    equal("Rust scoped", process([rust], shared), answer)
    for n in (1, 2, 4):
        grants = ["--grant", "input", "--grant", "out", "--grant", f"threads={n}"]
        cmd = speed.executable(engine, ir, tmp, grants)
        result = process(cmd, data)
        equal(f"{engine} threads={n}", result, expected)
        verify_waves(rows, result)
        print(f"{engine} threads={n} matches {len(rows)} requests {len(result)} bytes", flush=True)
        if engine == "native":
            for width in (256, 8):
                joined.sample(cmd[0], tmp, n, width)


def verify(engine, stage, tmp):
    cmd = [V, "run", HERE / "main.vva", *FLAGS, "--engine", engine,
           "--grant", "input", "--grant", "out"]
    if args.mutant:
        mutant(engine, tmp, cmd)
        return
    if stage >= 12:
        mistakes.verify(V, FLAGS, engine, tmp)
    rust = tmp / "reference"
    process(["rustc", "--edition=2021", HERE / "reference.rs", "-O", "-o", rust])
    rows = list(cases(stage))
    data, expected = batch(rows)
    shared, answer = batch([row for row in rows if not row[0].startswith(("probe ", "cost "))])
    equal("Rust", process([rust], shared), answer)
    if stage >= 11:
        ir = tmp / "main.vvair"
        process([V, "ir", HERE / "main.vva", *FLAGS, "-o", ir])
        cmd = speed.executable(engine, ir, tmp, ["--grant", "input", "--grant", "out"])
        speed.measure(cmd, engine, 1 if engine == "interpreter" else 5)
        speed.measure([rust], "Rust", 5, rust=True)
    result = process(cmd, data)
    equal(engine, result, expected)
    verify_waves(rows, result)
    if stage >= 13:
        verify_joined(engine, ir, tmp, rust)
    print(f"{engine} + Rust through {stage} complete {len(rows)}/{len(rows)} requests "
          f"{len(expected)} bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 14), required=True)
    parser.add_argument("--mutant", action="store_true")
    args = parser.parse_args()
    (ROOT / "target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "target") as scratch:
        try:
            verify(args.engine, args.through, Path(scratch))
        except Exception as exc:
            print(f"{args.engine} through {args.through} failed {exc}", file=sys.stderr)
            raise
