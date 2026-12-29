"""Check complete scripts against expected output on one engine and in Rust."""
import argparse
import difflib
import os
import re
import itertools
import shutil
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import benchmark
import controls
import joined
import oracle

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
V = Path(os.environ["VALVALIA_COMPILER"]).resolve()
OPTIONS = ["--no-store", "--library-dir", V.parent / "library"]
GRANTS = ["--grant", "input", "--grant", "out"]


def run(command, data=b""):
    result = subprocess.run(command, input=data, capture_output=True, timeout=180)
    if result.returncode:
        raise RuntimeError(f"{command}: {result.returncode}\n{result.stderr.decode(errors='replace')}")
    return result.stdout


def compare(name, expected, got):
    if got != expected:
        diff = difflib.unified_diff(expected.decode().splitlines(True),
                                    got.decode().splitlines(True), "expected", name)
        raise AssertionError("".join(diff)[:1600] or repr(got[:160]))


def cases(stage):
    for path in sorted((HERE / "fixtures").glob("*.in")):
        if int(path.name[:2]) <= stage:
            yield path.stem, path.read_bytes(), path.with_suffix(".out").read_bytes()

    if stage >= 3:
        script = b"video 1 1 24 2\n00\n10\n20\nsave 4 2\nsave 5 1\nend\n"
        yield "sample", script, oracle.simulate(script)

    if stage >= 4:
        script = b"video 1 1 12 1\n01\nsave 7 1 3\n02\nsave 8 1 2\n03\n04\nsave 9 1 2\nend\n"
        yield "future", script, oracle.simulate(script)

    if stage >= 5:
        script = b"video 1 1 25 1\n00\nsave 10 1 3\nsave 11 1 2\n01\nheld\n02\nheld\n03\nheld\nend\n"
        yield "retain", script, oracle.simulate(script)

    if stage >= 6:
        script = b"video 2 1 15 4\ntrace\n0102\n0102\n0103\n0201\nsave 1 4\nend\n"
        yield "adjacent", script, oracle.simulate(script)

    if stage >= 7:
        for masks in itertools.product(range(4), repeat=3):
            script = b"video 1 1 24 2\nstream\n00\n01\nsave 1 2\nsave 2 2\n"
            script += b"".join(b"step %d\n" % mask for mask in masks) + b"end\n"
            yield str(masks), script, oracle.simulate(script)
        script = b"video 1 1 60 2\nstream\n0a\n14\nsave 1 2\nsave 2 2 2\n"
        script += b"".join(b"%02x\nstep 2\n" % i for i in range(30, 47))
        script += b"step 1\nstep 0\nstep 1\nend\n"
        yield "pause", script, oracle.simulate(script)

    if stage >= 8:
        script = b"video 1 1 24 1\nstream\n00\nsave 1 1 2\nsave 2 1 1\nff\ncancel 1\n"
        script += b"save 3 1\nstep 3\ncancel 2\nheld\nend\n"
        yield "partial", script, oracle.simulate(script)

    if stage >= 9:
        script = b"video 2 1 10 2\nstream\ntrace\n0102\n0203\nsave 1 2\nsave 2 2\n"
        script += b"step 3\nrace 3 2\nsave 3 1\nstep 2\nstep 0\nend\n"
        yield "join", script, oracle.simulate(script)

    if stage >= 10:
        script = b"video 2 1 10 2\nstream\nstats\n0102\n0203\nsave 1 2\nsave 2 2 1\n"
        script += b"step 1\nsave 3 2 4\n0304\nstep 3\nrace 7 2\nend\n"
        yield "drain", script, oracle.simulate(script)

    if stage >= 11:
        for shape in ("overlap", "disjoint"):
            for layout in ("shared", "copy"):
                script = benchmark.workload(layout, shape)
                yield f"{shape}-{layout}", script, oracle.simulate(script)

    if stage >= 13:
        # Four disjoint full-length saves and an unrelated full window.
        lines = ["video 1 1 240 32", "stream", "workers reverse", "stats"]
        for i in range(288):
            lines.append(f"{i % 256:02x}")
            if i in (31, 95, 159, 223):
                lines.append(f"save {i} 32 32")
        lines.extend(["step 0", "end"])
        script = ("\n".join(lines) + "\n").encode()
        expected = oracle.simulate(script)
        assert b"peak 288 8 4\ntraffic 0 512\nshutdown 66 65 256 0 4 0\n" in expected
        yield "maximum retention", script, expected


def mutation(engine, work, command):
    script = (HERE / "fixtures/07-base.in").read_bytes()
    expected = oracle.simulate(script)
    compare("base fixture", expected, (HERE / "fixtures/07-base.out").read_bytes())
    compare("correct", expected, run(command, script))
    scratch = work / "wrong"
    scratch.mkdir()
    for path in HERE.glob("*.vva"):
        shutil.copy(path, scratch)
    encoder = scratch / "encoder.vva"
    text = encoder.read_text()
    update = "self.previous = raw.to_vec();"
    assert text.count(update) == 1
    encoder.write_text(text.replace(update, "if !delta { " + update + " }"))
    wrong = run([*command[:2], scratch / "main.vva", *command[3:]], script)
    try:
        compare("wrong", expected, wrong)
    except AssertionError as diff:
        print(diff)
    else:
        raise AssertionError("mutation escaped")
    defect = expected.replace(b"packet 1 2 xor 0a", b"packet 1 2 xor 14")
    defect = defect.replace(b"row 1 2 1e", b"row 1 2 00")
    assert defect != expected
    compare("specific defect", defect, wrong)
    print(f"PASS {engine} encoder control 2/2 complete")


def combine(batch):
    data = b"".join(script for _, script, _ in batch)
    pieces = []
    offset = 0
    for _, script, output in batch:
        def renumber(match):
            return b"error %d " % (int(match[1]) + offset)
        pieces.append(re.sub(rb"(?m)^error ([1-9][0-9]*) ", renumber, output))
        offset += script.count(b"\n")
    expected = b"".join(pieces)
    assert batch and len(data) <= 131072
    return data, expected


def limits(command, rust):
    largest = bytes(range(256)).hex().encode() * 16
    frame = b"video 64 64 240 32\n" + largest + b"\nget 0\nend\n"
    bounds = [
        (frame, b"frame 0 " + largest + b"\n"),
        (b"video 1 1 24 1\n" + b"fe\n" * 4096 + b"aa\nget 4095\nend",
         b"error 4098 1 limit\nframe 4095 fe\n"),
        (b"video 1 1 24 1\n4\xff\n\n0a\nget 0",
         b"error 2 2 ascii\nerror 3 1 length\nframe 0 0a\nerror 6 1 end\n"),
        (b"x" * 131072, b"error 1 1 closed\n"),
        (b"x" * 131073, b"error 0 131073 size\n"),
    ]
    for i, (script, expected) in enumerate(bounds):
        compare(f"Rust limit {i}", expected, run([rust], script))
        compare(f"recorder limit {i}", expected, run(command, script))
    print(f"PASS {len(bounds)}/{len(bounds)} input boundaries + Rust", flush=True)


def check(engine, stage, work, mutate):
    command = [V, "run", HERE / "main.vva", *OPTIONS, "--engine", engine, *GRANTS]
    if stage >= 13:
        command.extend(["--grant", "threads=1"])
    if mutate:
        return mutation(engine, work, command)
    batch = list(cases(stage))
    data, expected = combine(batch)
    rust = work / "rust"
    run(["rustc", "--edition=2021", "-O", HERE / "witness.rs", "-o", rust])
    compare("rust", expected, run([rust], data))
    got = run(command, data)
    compare(engine, expected, got)
    if stage >= 3:
        assert oracle.unpack(got, work) >= 5
    if stage >= 7:
        assert oracle.unpack(oracle.reassemble(got), work) >= 131
    if stage >= 12:
        controls.check(V, OPTIONS, engine, work, run)
    if stage >= 13:
        joined.check(V, OPTIONS, GRANTS, engine, work, rust, run, compare, combine)
        limits(command, rust)
    print(f"PASS {engine} through {stage} + Rust, {len(batch)}/{len(batch)} scripts, "
          f"{len(got.splitlines())} lines complete")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 14), required=True)
    parser.add_argument("--mutation", action="store_true")
    args = parser.parse_args()
    (ROOT / "target").mkdir(exist_ok=True)
    with TemporaryDirectory(dir=ROOT / "target") as directory:
        check(args.engine, args.through, Path(directory), args.mutation)
