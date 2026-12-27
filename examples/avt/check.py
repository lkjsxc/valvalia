"""Compare the translated parser with the pinned Rust parser on identical feeds."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PIN = "eb5a8f47a23d929fdf7d0e942923052eac38ef04"
FILES = ["ansi.rs", "ansi/dcs.rs", "charset.rs", "color.rs"]


def reference(repo, tmp):
    for file in FILES:
        path = tmp / file
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(subprocess.check_output(
            ["git", "-C", repo, "show", f"{PIN}:src/{file}"]))
    shutil.copy(HERE / "reference.rs", tmp)
    subprocess.run(["rustc", "--edition=2024", "-Adead_code", "reference.rs"],
                   cwd=tmp, check=True)
    return tmp / "reference"


def traces():
    # One reset per case. Compare each split both with and without restoring.
    yield ["\x1b[31", "m!"]
    yield ["", "m!"]
    # Adapted from avt ansi.rs (Apache-2.0, see LICENSE), dump_restores_non_ground_state_continuations and its neighbours.
    for prefix, suffix in [
        ("\x1b", "7X"), ("\x1b[?5", "WX"), ("\x1b(", "0X"), ("\x1b[", "3;4HX"),
        ("\x1b[ ", "qX"), ("\x1b[:", "mX"), ("\x1b]", "133;A\x07X"),
        ("\x1b[;1;;38:2:1:2:3;", "mX"), ("\x1b[1;2!", "pX"),
        ("\x1bP1;2 ", "qignored\x1b\\X"),
    ]:
        yield [prefix, suffix]
    for prefix in ["P", "P ", "P1;2", "Pz", "P:", "X", "^", "_", "k"]:
        yield ["\x1b" + prefix, "qignored\x1b\\X"]
    yield ["a中🙂", "e\u0301\x7fhello", "\r\n\t\b\v\f\x0e\x0f"]
    yield ["".join(map(chr, range(160))), "done"]
    yield ["\x1b" + c for c in "78cDEHM"] + ["\x1b#8\x1b(0\x1b)0\x1b(B\x1b)B"]
    yield ["\x9b8;24;80" + chr(i) for i in range(64, 127)]
    for n in (0, 1, 2, 3, 4, 5, 22):
        yield [f"\x1b[{n}{op}" for op in "JKWg"]
    for params in ["4;20;4;4;20;1", "?1;6;7;25;47;1047;1048;1049;2004;77", "?"]:
        yield ["\x1b[" + params, "h\x1b[" + params + "l"]
    yield ["\x1b[1234567\n", "89;65536H", "\x9b65535;1r", "\x9b:4m"]
    yield ["\x1b[" + ";".join(str(i) for i in range(k, k + 30)) + "m" for k in range(0, 120, 30)]
    for colors in ["38;5;255;48;2;256;257;42", "48:5:300;38:2::5:6:7", "38;2",
                   "48;2;3;1", "38:5;48;9;21", "38:2:1:2:3:4:5", "1;" * 34 + "2"]:
        yield ["\x1b[" + colors, "m!"]
    for marker in ["A", "B;x", "C", "D", "D;0", "D;255;x", "D;256", "D;+1", "D;中", "E"]:
        yield ["\x1b]133;", marker, "\x07\x9d133;" + marker, "\x1b", "\\x"]
    for end in ["\x18", "\x1a", "\x9c", "\x84", "\x1b7", "\x9b2J"]:
        yield ["\x9d133;A", end, "x"]
        yield ["\x901$t2;3;1;@;@;I;0;2;@;BBBB", end, "x"]
    yield ["\x9d133;D;" + "0" * 1017, "中7X\x07", "end"]
    for flags in "@AHIX":
        yield ["\x1bP1", "$", "t65535;0;1;@;@;", flags, ";0;2;@;BBBB\x1b", "\\end"]
    for header in ["1$", "01$", "65537$", "1;2$", "?1$", "1$$", "2$"]:
        yield ["\x90" + header, "t3;4;1;@;@;I;0;2;@;BBBB\x9c", "x"]
    for row in ["", "65536", "+1", "1\x7f", "中", "0" * 106, "0" * 107, "0" * 129]:
        yield ["\x901$t" + row, ";4;1;@;@;A;0;2;@;BBBB\x9c", "x"]
    for text in ["\x1b[38:2::22:33:44mhello\x1b[0m", "\x1b]133;D;42\x1b\\!",
                 "\x1bP1$t2;3;1;@;@;H;0;2;@;BBBB\x9c!"]:
        yield list(text)


def stream(restore):
    separator = b"\xfe" if restore else b"\xff"
    return b"".join(separator.join(s.encode() for s in case) + b"\xfd" for case in traces())


def run(cmd, data):
    return subprocess.run(cmd, input=data, stdout=subprocess.PIPE, check=True).stdout


def transitions():
    # One prefix for each of the 14 parser states. Resume with a control,
    # ASCII, or a printable Unicode scalar, then observe a common suffix.
    states = ["", "\x1b", "\x1b(", "\x9b", "\x9b31", "\x9b!", "\x9b:", "\x90",
              "\x901", "\x901$", "\x901$t2;3;1;@;@;I;0;2;@;BBBB", "\x90:", "\x9d133;A", "\x98"]
    return b"".join(p.encode() + b"\xfe" + chr(c).encode() + b"\xffm!7\x1b\\Z\xfd"
                    for p in states for c in [*range(161), 0x4e2d, 0x1f642])


def changed(tmp, source, name, old, new):
    text = (HERE / source).read_text()
    if text.count(old) != 1:
        raise SystemExit(f"missing or ambiguous edit in {source}")
    path = tmp / name
    path.write_text(text.replace(old, new))
    return path


def compare(label, expected, actual):
    if expected != actual:
        i = next((i for i, (a, b) in enumerate(zip(expected, actual)) if a != b),
                 min(len(expected), len(actual)))
        raise SystemExit(f"{label} at byte {i}: expected {expected[i:i+64]!r}, got {actual[i:i+64]!r}")


def check(compiler, repo, tmp):
    rust = reference(repo, tmp)
    plain = stream(False)
    restored = stream(True)
    answer = run([rust], plain)
    compare("Rust restore", answer, run([rust], restored))
    matrix = transitions()
    matrix_answer = run([rust], matrix)
    compare("Rust state transitions", matrix_answer, run([rust], matrix.replace(b"\xfe", b"\xff")))
    data = plain + restored + matrix
    expected = answer + answer + matrix_answer
    cases = data.count(b"\xfd")
    feeds = sum(line == b"." for line in expected.split(b"\n"))
    print(f"{cases} cases, {feeds} feeds, {len(expected)} bytes")
    print("input", hashlib.sha256(data).hexdigest())
    print("Rust ", hashlib.sha256(expected).hexdigest(), flush=True)

    shutil.copy(HERE / "ansi.vva", tmp)
    lost = changed(tmp, "main.vva", "lost.vva", "parser.feed(&saved,", 'parser.feed("",')
    retained = changed(tmp, "reuse.vva", "retained.vva",
                       "out.write(run.as_bytes());\n    input.clear();",
                       "input.clear();\n    out.write(run.as_bytes());")
    short = b"\x1b[31\xfem!\xfd"
    red = run([rust], short)
    fresh = run([rust], b"\xfem!\xfd")
    if red == fresh:
        raise SystemExit("reference cannot distinguish pending SGR from ground")

    for engine in ["interpreter", "native"]:
        cmd = [compiler, "run"]
        flags = ["--engine", engine, "--grant", "out"]
        compare(engine + " reuse", b"helloagain", run(cmd + [HERE / "reuse.vva"] + flags, b""))
        flags.extend(["--grant", "input"])
        compare(engine, expected, run(cmd + [HERE / "main.vva"] + flags, data))
        # Demand a successful execution with exactly the fresh parser's output.
        compare(engine + " lost prefix", fresh, run(cmd + [lost] + flags, short))
        print(f"{engine} matched Rust, rejected lost prefix, reused input", flush=True)

    result = subprocess.run([compiler, "check", retained], capture_output=True)
    diagnostic = b"retained.vva:6:5: E_BORROW input conflicts with shared borrow held by run"
    if result.returncode != 1 or diagnostic not in result.stderr:
        raise SystemExit(f"unexpected retained run result: {result}")
    print(diagnostic.decode())


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: python3 check.py VALVALIA AVT_GIT_TREE")
    with tempfile.TemporaryDirectory() as tmp:
        check(sys.argv[1], Path(sys.argv[2]).resolve(), Path(tmp))
