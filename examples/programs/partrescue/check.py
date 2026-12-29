"""Exact, cumulative checks. Run from any directory with VALVALIA_COMPILER set."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

from oracle import Model, archive, command as request

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
V = Path(os.environ["VALVALIA_COMPILER"]).resolve()
FLAGS = ["--no-store", "--library-dir", V.parent / "library"]


def run(command, data="", timeout=45):
    p = subprocess.run(command, input=data.encode() if isinstance(data, str) else data, capture_output=True,
                       timeout=timeout, cwd=ROOT / "target")
    if p.returncode or p.stderr:
        raise SystemExit(f"{command} exited {p.returncode}\n{p.stderr.decode()[:3000]}")
    return p.stdout.decode()


def compare(label, got, want):
    if got != want:
        a, b = got.splitlines(keepends=True), want.splitlines(keepends=True)
        i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
        raise SystemExit(f"{label} line {i+1} got {a[i:i+3]!r}, expected {b[i:i+3]!r}")


def packs(n):
    cases = (HERE / "fixtures/pack.txt").read_text().splitlines()
    for width in (1, 16):
        for length in range(3*width-1, 3*width+2):
            data = bytes(range(length))
            cases.append(f"P 3 {width} {data.hex()}")
    if n >= 2:
        cases += ["P 3 1 000000123412", "P 1 1 8000ff", "P 2 16 " + "aa"*64]
    for case in cases:
        _, c, w, s = case.split()
        data = bytes.fromhex(s) if s != "-" else b""
        want = archive(data, int(c), int(w))
        blocks = [l.split()[3] for l in want.splitlines() if l.startswith("D ")]
        assert bytes.fromhex("".join(blocks))[:len(data)] == data
        yield case + "\n", want


def listed(frame, reverse=False):
    head, *body, dot = frame.splitlines()
    if reverse:
        body.reverse()
    return "\n".join([head + " list", *body, dot]) + "\n"


def records():
    base = archive(b"ABC", 2, 1)
    lost = base.replace("D 1 1 00", "D 1 1 ?")
    for a in [base, lost, archive(b"", 3, 16), archive(bytes(range(37)), 2, 16)]:
        yield listed(a, True), a
    for old, new, record, why in [
        ("G 2", "G 1", 1, "dimensions"), ("2 1 3", "2 1 2", 1, "dimensions"),
        ("G 2", "G -2", 1, "number"), ("G ", "GX ", 1, "header"),
        ("D 1 1 00", "D 1 0 ?", 5, "duplicate"), ("C 1", "C 0", 9, "duplicate"),
        ("R 0", "R 2", 6, "coordinate"), ("D 0 1", "D 0 2", 3, "coordinate"),
        ("D 0 1", "X 0 1", 3, "record"), ("42", "4z", 3, "hex"),
        ("43", "0043", 4, "size"), ("D 1 1 00", "D 1 1 01", 5, "padding"),
        ("D 1 1 00\n", "", 9, "missing"), ("R 0 03\n", "", 9, "missing"),
        ("C 0 02", "C 0 ?", 8, "size"), ("C 1 42", "C 1 4X", 9, "hex"),
        ("D 0 1 42", "D 0 1", 3, "fields"),
    ]:
        assert old in base, old
        yield base.replace(old, new, 1), f"error {record} {why}\n"


def scans():
    samples = [archive(b"ABCD", 2, 1, losses) for losses in ([0], [0, 1], [0, 3], [])]
    samples += [archive(b"ABCD", 2, 1).replace("R 0 03", "R 0 01"),
                archive(bytes(range(37)), 2, 16, [2, 3])]
    for frame in samples:
        m = Model(frame)
        m.scan()
        yield request(frame, "scan"), m.text()


def disagreements():
    conflict = archive(b"ABCD", 2, 1, [0]).replace("C 0 02", "C 0 03")
    both = archive(b"ABCD", 2, 1, [0, 3]).replace("C 1 06", "C 1 07")
    padding = archive(b"ABC", 2, 1, [3]).replace("R 1 43", "R 1 42").replace("C 1 42", "C 1 43")
    yield conflict
    yield both
    yield padding
    yield conflict.replace("R 1 07", "R 1 00").replace("C 1 06", "C 1 00")
    yield both.replace("C 0 02", "C 0 ff")
    yield archive(b"ABCD", 2, 1).replace("R 0 03", "R 0 ff").replace("R 1 07", "R 1 00")


def steps():
    for frame in [*(archive(b"ABCD", 2, 1, lost) for lost in [[], [0], [0, 1]]),
                  *disagreements()]:
        m = Model(frame)
        m.step()
        yield request(frame, "step"), m.text()


def rounds():
    chain = archive(b"123456789", 3, 1, [0, 1, 4, 5, 8])
    assert Model(chain).restore().count("round ") == 4  # includes final clean scan
    samples = [chain, archive(b"123456789", 3, 1, [0, 4, 8]),
               archive(b"123456789", 3, 1, [0, 2, 6, 8]),
               archive(bytes(range(102)), 3, 16, [0, 1, 4, 5, 8]),
               archive(b"", 3, 16), archive(b"\x00", 2, 1, [1]), *disagreements()]
    for frame in samples:
        yield request(frame, "trace"), Model(frame).restore()
        yield frame, Model(frame).restore(False)


def control():
    intact = archive(b"ABCD", 2, 1)
    damaged = (HERE / "fixtures/damaged.txt").read_text()
    assert damaged == archive(b"ABCD", 2, 1, [0, 1, 2])
    return intact + damaged, Model(intact).restore(False) + Model(damaged).restore(False)


def mutant(engine, work, cmd):
    scratch = work / "mutant"
    scratch.mkdir()
    for source in HERE.glob("*.vva"):
        (scratch / source.name).write_bytes(source.read_bytes())
    path = scratch / "agreement.vva"
    text = path.read_text()
    marker = "actions.push(Action::Install);\n            actions.push(Action::Retire);"
    assert text.count(marker) == 1
    path.write_text(text.replace(marker, "actions.push(Action::Discard); actions.push(Action::Discard);"))
    bad = cmd.copy()
    bad[2] = scratch / "main.vva"
    data, want = control()
    actual = run(bad, data)
    try:
        compare(engine, actual, want)
    except SystemExit as diff:
        compare("specific mutant outcome", actual, "file 41424344\nmissing 0 0\n")
        print(f"mutant rejected after intact control, {diff}")
    else:
        raise SystemExit("discarded matching offers escaped")


def resumes():
    for data in [b"ABCD", b"ABC"]:
        frame = archive(data, 2, 1, range(4))
        padded = data.ljust(4, b"\0")
        for pos, value in list(enumerate(padded)) + [(0, 64)]:
            m = Model(frame)
            m.restore()
            coord = divmod(pos, 2)
            m.cells[coord] = bytes([value])
            result = m.restore()
            yield request(frame, "trace") + f"U {coord[0]} {coord[1]} {value:02x}\n", result
            if pos == 0 and value == 64:
                if len(data) == 3:
                    assert result.endswith("padding 1 1\n")
                    assert (HERE / "fixtures/resume.txt").read_text() == frame + "U 0 0 40\n"
                else:
                    assert result.endswith("file 40434245\n")
    frame = archive(b"ABCDE", 3, 1, [0, 1, 3, 4])
    m = Model(frame)
    m.restore()
    retry = ""
    for supply, reason in [("0 2 43", "known"), ("1 0 0041", "size"),
                           ("0 1 G0", "hex"), ("2 0 01", "coordinate")]:
        retry += "U " + supply + "\n"
        m.log.append("error 1 " + reason)
    m.cells[0, 0] = b"A"
    yield request(frame, "trace") + retry + "U 0 0 41\n", m.restore()
    yield frame + "Q\nU 0 0 41\n", Model(frame).restore(False) + "abandoned\nerror 1 inactive\n"
    pad = archive(b"ABC", 2, 1, range(4))
    yield pad + "U 1 1 01\nQ\n", Model(pad).restore(False) + "error 1 padding\nabandoned\n"


def audits():
    for frame in [*disagreements(), (HERE / "fixtures/damaged.txt").read_text(),
                  archive(b"ABCD", 2, 1, [0, 1, 2, 3]), archive(b"A", 1, 1, [0]),
                  archive(bytes(range(49)), 2, 16, [0, 1, 2])]:
        yield request(frame, "audit"), Model(frame).restore(audit=True)


def serial():
    frames = [archive(b"ABCD", 2, 1, [0, 1, 2]), archive(b"x", 1, 1, [0]),
              archive(b"", 1, 16), archive(b"abcdefghi", 3, 1, [0, 1, 4, 5, 8]),
              archive(bytes(range(70)), 3, 16, [0, 1, 3]), *disagreements()]
    for count in range(1, 5):
        for frame in frames:
            yield request(frame, f"audit {count} serial"), Model(frame).restore(audit=True)
        stalled = archive(b"ABCD", 2, 1, range(4))
        m = Model(stalled)
        m.restore(audit=True)
        m.cells[1, 1] = b"D"
        yield request(stalled, f"audit {count} serial") + "U 1 1 44\n", m.restore(audit=True)
    for invalid in [0, 5]:
        yield request(frames[0], f"audit {invalid}"), "error 1 workers\n"


def deliveries():
    a = archive(b"ABCD", 2, 1, [0])
    b = archive(b"1234", 2, 1, [0])
    failures = "".join("refused " + why + "\n" for why in
                       ["duplicate", "stale", "missing", "value", "coordinate", "missing"])
    for workers in (1, 2, 4):
        yield a, Model(a).restore(False)
        first = Model(a).restore().replace("round 2", failures + "retry\nround 2")
        again = Model(b).restore().replace("round 2", failures + "replay refused stale\nretry\nround 2")
        mode = f"retry {workers}"
        yield request(a, mode) + request(b, mode), first + again
    yield a, Model(a).restore(False)
    damaged = archive(b"ABCD", 2, 1, [0, 1, 2])
    want = Model(damaged).restore()
    for i in (2, 3):
        want = want.replace(f"round {i}", failures + f"retry\nround {i}")
    yield request(damaged, "retry 3"), want
    # Two initially incomplete lines can become contradictory only on recheck.
    late = archive(b"ABCD", 2, 1, [0, 1]).replace("R 0 03", "R 0 00")
    yield late, "bad R 0\n"
    yield request(late, "audit 4"), Model(late).restore(audit=True)


def cases(n):
    if n >= 10:
        yield from deliveries()
    if n >= 9:
        yield from serial()
    if n >= 8:
        yield from audits()
    if n >= 7:
        yield from resumes()
    if n >= 6:
        yield control()
        yield from rounds()
    if n >= 5:
        yield from steps()
    if n >= 4:
        yield from scans()
    if n >= 3:
        yield from records()
    yield from packs(n)
    for command, why in [("P 0 1 -", "dimensions"), ("P 1 2 00", "dimensions"),
                         ("P 33 1 -", "dimensions"), ("P 1 1 " + "ff"*33, "length"),
                         ("P 1 1 a", "size"), ("P 1 1 fg", "hex")]:
        yield command + "\n", f"error 1 {why}\n"
    if n >= 10:
        stalled = archive(b"ABCD", 2, 1, range(4))
        yield stalled, Model(stalled).restore(False)


def stream(items):
    return ("".join(group) for group in zip(*items))


def ordinary(engine, stage, work, rust, cmd):
    data, want = stream(packs(stage))
    compare("Rust", run([rust], data), want)
    if stage >= 6:
        data, want = stream(rounds())
        compare("Rust rescan", run([rust], data), want)
    if stage >= 11:
        scoped, expected = stream((frame.replace(" trace", " trace 4"), expected)
                                  for frame, expected in rounds() if " trace" in frame)
        compare("Rust scoped", run([rust, "keep"], scoped), expected)
    batch = list(cases(stage))
    data, want = stream(batch)
    compare(engine, run(cmd, data), want)
    if stage >= 6:
        mutant(engine, work, cmd)
    print(f"PASS {engine} complete {len(batch)}/{len(batch)} cases and Rust packing, "
          f"{len(want)} output bytes")


SECTIONS = {"ordinary": 1, "speed": 11, "mistakes": 12, "sender": 13,
            "boundaries": 13, "matrix": 13, "exhaustive": 13}


def check(args, work):
    engine, stage = args.engine, args.through
    expected = [s for s in SECTIONS if SECTIONS[s] <= stage]
    selected = [args.section] if args.section else expected
    if any(s not in expected for s in selected):
        raise SystemExit("section unavailable at this stage")
    if args.section != "exhaustive" and (args.start, args.stop) != (0, 64):
        raise SystemExit("ranges require --section exhaustive")
    if not 0 <= args.start < args.stop <= 64:
        raise SystemExit("invalid range")
    if args.threads and args.section != "matrix":
        raise SystemExit("thread selection requires --section matrix")

    main = HERE / "main.vva"
    cmd = [V, "run", main, *FLAGS, "--engine", engine,
           "--grant", "input", "--grant", "out"]
    if stage >= 13:
        cmd += ["--grant", "threads=1"]
    if "ordinary" in selected or "speed" in selected:
        rust = work / "comparison"
        run(["rustc", "--edition=2021", "-O", HERE / "witness.rs", "-o", rust])
    if "ordinary" in selected:
        ordinary(engine, stage, work, rust, cmd)
    if "speed" in selected:
        from speed import measure
        measure(engine, run, compare, cmd, rust)
    if "mistakes" in selected:
        import mistakes
        mistakes.check(engine, V, FLAGS, work, run)
    if stage >= 13:
        import parallel
    if "sender" in selected:
        ir = work / "send.vvair"
        run([V, "ir", main, *FLAGS, "--entry", "send", "-o", ir])
        parallel.sender(run, compare, [V, "run", ir, *FLAGS, "--engine", engine, "--entry", "send",
                                       "--grant", "input", "--grant", "out", "--grant", "args"])
    if set(selected) & {"boundaries", "matrix", "exhaustive"}:
        ir = work / "rescue.vvair"
        run([V, "ir", main, *FLAGS, "-o", ir])
        parallel.paired(ir)
        runner = [V, "run", ir, *FLAGS, "--engine", engine]
    if "boundaries" in selected:
        parallel.boundaries(run, compare, [*runner, *parallel.grants(4)])
    if "matrix" in selected:
        for n in ([args.threads] if args.threads else [1, 2, 4]):
            parallel.matrix(run, compare, runner, disagreements, n)
            if engine == "native":
                parallel.observe(run, compare, [V, "build", ir, *FLAGS], work, n)
    if "exhaustive" in selected:
        from exhaustive import population
        data, want, unique, several = population(args.start, args.stop)
        compare("binary grids", run([*runner, *parallel.grants(4)], data, timeout=1200), want)
        print(f"PASS binary grids originals [{args.start},{args.stop}) "
              f"unique={unique} stalled={several} cases={unique+several}")
    print(f"PASS {engine} through {stage} complete {len(selected)}/{len(selected)} "
          f"requested sections {','.join(selected)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True, choices=range(1, 14))
    parser.add_argument("--section", choices=SECTIONS)
    parser.add_argument("--threads", type=int, choices=(1, 2, 4))
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--stop", type=int, default=64)
    args = parser.parse_args()
    (ROOT / "target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "target") as tmp:
        check(args, Path(tmp))
