"""Run the real entry once per document, checking both streams and status."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import NamedTuple


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ENTRY = HERE.relative_to(ROOT) / "main.vva"
DEMO = HERE / "demo"


class Case(NamedTuple):
    name: str
    source: bytes
    edits: bytes
    subtitles: bytes
    side: bytes
    status: int = 0


def stamp(ms):
    seconds, millis = divmod(ms, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02},{millis:03}"


def block(label, start, end, text):
    return f"{label}\n{stamp(start)} --> {stamp(end)}\n{text}\n\n".encode()


def sampled(name, cues, clips):
    source = b"".join(block(*cue) for cue in cues)
    edits = "".join(f"{a} {b} {gap}\n" for a, b, gap in clips).encode()
    runs = []
    cursor = 0
    for clip, (left, right, gap) in enumerate(clips, 1):
        cursor += gap
        # Give every active source ordinal a separate mark at this tick.
        # Close its run when the next tick lacks that mark. Flush at each cut.
        opened = {}
        for tick in range(left, right + 1):
            marks = {i for i, (_, a, b, _) in enumerate(cues, 1)
                     if tick < right and a <= tick < b}
            for i in opened.keys() - marks:
                first, at = opened.pop(i)
                runs.append((at, clip, i, first, tick, cursor))
            for i in marks - opened.keys():
                opened[i] = tick, cursor
            if tick < right:
                cursor += 1

    srt = bytearray()
    side = bytearray()
    for n, (at, clip, i, first, last, end) in enumerate(sorted(runs), 1):
        label, _, _, text = cues[i - 1]
        srt.extend(block(n, at, end, text))
        side.extend(f"map {n} {clip} {i} {label} {first} {last}\n".encode())
    return Case(name, source, edits, bytes(srt), bytes(side))


REPEAT = sampled("repeat", [("7", 10, 30, "again")], [(15, 25, 0), (15, 25, 5)])


def cases():
    yield REPEAT
    demo = sampled("demo", [
        ("73", 18, 35, "水面に、\n  two  ripples."),
        ("003", 10, 30, "A stone!"),
        ("73", 25, 40, "Splash?"),
    ], [(20, 32, 3), (10, 18, 0), (20, 32, 5)])
    if (DEMO / "source.srt").read_bytes() != demo.source.rstrip(b"\n") + b"\n":
        raise ValueError("demo source changed")
    if (DEMO / "edits.txt").read_bytes() != demo.edits:
        raise ValueError("demo edits changed")
    yield demo._replace(source=(DEMO / "source.srt").read_bytes())

    mixed = sampled("BOM CRLF ties and boundaries", [
        ("099", 19, 23, "one\n 两  字  "),
        ("2", 15, 26, "two!?"),
        ("1", 0, 35, "through"),
        ("2", 10, 20, "touch left"),
        ("3", 25, 28, "touch right"),
        ("83", 19, 21, "<i>tags</i>"),
        ("8", 23, 23, "empty"),
    ], [(20, 25, 2), (24, 29, 0), (10, 20, 8), (35, 40, 0)])
    yield mixed._replace(
        source=b"\xef\xbb\xbf" + mixed.source.rstrip(b"\n").replace(b"\n", b"\r\n"),
        edits=mixed.edits.replace(b" ", b"\t").replace(b"\n", b"\r\n"))
    yield sampled("no intersection", [("8", 0, 3, "off")], [(3, 7, 1)])
    yield sampled("empty edits", [("1", 0, 2, "skip")], [])
    many = [(str(256 - i), i, i + 1, f"line {i}") for i in range(256)]
    cuts = [(255 - i * 8, 256 - i * 8, i % 2) for i in range(32)]
    maximum = sampled("256 cues and 32 clips", many, cuts)
    yield maximum

    # Hand calculation, no iteration over the gap. A 1003 ms clip
    # starts at 99:59:58,996 and reaches the last encodable millisecond.
    yield Case("hours", b"31\n01:02:03,004 --> 01:02:04,009\nlate\n",
               b"3723005 3724008 359998996\n",
               b"1\n99:59:58,996 --> 99:59:59,999\nlate\n\n",
               b"map 1 1 1 31 3723005 3724008\n")

    def bad(name, line, code, source=REPEAT.source, edits=REPEAT.edits, where="source"):
        return Case(name, source, edits, b"", f"error {where} {line} {code}\n".encode(), 2)

    for name, start in [("minute", "00:60:00,000"), ("second", "00:00:60,000"),
                        ("reverse", "00:00:01,001"), ("separator", "00:00:00.001"),
                        ("multibyte", "00:00:00,é1")]:
        header = f"1\n{start} --> 00:00:01,000\nx".encode()
        yield bad(name, 6, "timing", REPEAT.source + header)
    yield bad("bare CR", 3, "line-ending", REPEAT.source.replace(b"again", b"a\rb"))
    yield bad("invalid UTF-8", 4, "encoding", REPEAT.source[:-1] + b"\x80\n")
    yield bad("number", 1, "number", b"+" + REPEAT.source)
    yield bad("no payload", 3, "payload", REPEAT.source.replace(b"again", b" \t"))
    yield bad("cue count", 1025, "count", maximum.source + REPEAT.source)
    for name, line, code, edits in [
        ("clip count", 33, "count", maximum.edits + b"0 1 0\n"),
        ("backward interval", 2, "clip", b"0 5 0\n20 19 0"),
        ("edits encoding", 2, "encoding", b"0 5 0\n0 5 \xff"),
        ("decimal overflow", 1, "clip", b"0 1 18446744073709551616"),
        ("cursor overflow", 2, "output-overflow", b"15 25 0\n0 1 18446744073709551615"),
        ("100 hours", 2, "output-overflow", b"15 25 0\n40 41 359999989"),
        ("edit bytes", 2, "size", b"0 1 0\n" + b" " * 4091),
    ]:
        yield bad(name, line, code, edits=edits, where="edits")


def mutant(folder):
    # Change only the data producer, keeping the parser, both traversal
    # paths, grants and input identical. Never touch the working sources.
    folder.mkdir()
    for path in HERE.glob("*.vva"):
        shutil.copyfile(path, folder / path.name)
    plan = folder / "clips.vva"
    text = plan.read_text()
    for before, after in [
        ("let mut fragments = Vec::new();",
         "let mut fragments = Vec::new();\n    let mut seen = vec![false; cues.len()];"),
        ("fragments.push(part);",
         "if !seen[part.cue] { seen[part.cue] = true; fragments.push(part); }"),
    ]:
        if text.count(before) != 1:
            raise ValueError(f"mutation site changed: {before}")
        text = text.replace(before, after)
    plan.write_text(text)
    return (folder / "main.vva").relative_to(ROOT)


def run(engine, folder, entry, case):
    (folder / "source.srt").write_bytes(case.source)
    argv = [os.environ["VALVALIA_COMPILER"], "run", str(entry), "--engine", engine,
            "--grant", f"files={folder}", "--grant", "input", "--grant", "out",
            "--grant", "err", "--grant", "status"]
    proc = subprocess.run(argv, cwd=ROOT, input=case.edits, capture_output=True, timeout=60)
    actual = proc.returncode, proc.stdout, proc.stderr
    expected = case.status, case.subtitles, case.side
    if actual != expected:
        raise AssertionError(f"{case.name}: got {actual!r}, expected {expected!r}")


def main(engine):
    suite = list(cases())
    count = len(suite) + 1
    passed = 0
    try:
        target = ROOT / "target"
        target.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target, prefix="cutsubs-") as tmp:
            folder = Path(tmp) / "fixtures"
            folder.mkdir()
            for case in suite:
                run(engine, folder, ENTRY, case)
                passed += 1
                print(f"ok {case.name}", flush=True)

            # Require exactly the missing second occurrence, including its
            # side record. A refusal, timeout or trap fails this control.
            first = b"1\n00:00:00,000 --> 00:00:00,010\nagain\n\n"
            second = b"2\n00:00:00,015 --> 00:00:00,025\nagain\n\n"
            row = b"map 1 1 1 7 15 25\n"
            if (REPEAT.subtitles != first + second or
                    REPEAT.side != row + b"map 2 2 1 7 15 25\n"):
                raise AssertionError("repeat oracle disagrees with hand calculation")
            wrong = REPEAT._replace(name="deduplicated", subtitles=first, side=row)
            run(engine, folder, mutant(Path(tmp) / "mutant"), wrong)
            passed += 1
            print("ok mutant exited 0, lost [15,25) and map 2 only")
    except Exception as error:
        print(f"{engine} expected={count} completed={passed} results={passed} failed {error}")
        return 1
    print(f"{engine} expected={count} completed={passed} results={passed} complete "
          "all stream and status comparisons matched")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("interpreter", "native"):
        sys.exit("usage: check.py interpreter|native")
    sys.exit(main(sys.argv[1]))
