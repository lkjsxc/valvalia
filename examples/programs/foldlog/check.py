"""Compare Fold Log with a split-based oracle and check two scratch variants."""

import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
MAIN = HERE / "main.vva"
COMPILER = os.environ.get("VALVALIA_COMPILER", "valvalia")


def diagnostic(line):
    parts = line.split(b":", 3)
    if len(parts) != 4:
        return None
    file, row, col, tail = parts
    if not file or not tail.startswith(b" "):
        return None
    for number in (row, col):
        if not number.isdigit() or number.startswith(b"0"):
            return None
    code, _, message = tail[1:].partition(b" ")
    if len(code) != 5 or code[:1] not in (b"E", b"W") or not code[1:].isdigit():
        return None
    if message:
        return file, row, col, code, message
    return None


def oracle(data):
    lines = data.split(b"\n")
    if not lines[-1]:
        lines.pop()
    if len(lines) > 128 or any(len(line) > 160 or not line.isascii() for line in lines):
        return b"invalid input\n"
    counts = {}
    originals = {}
    unmatched = 0
    for line in lines:
        key = diagnostic(line)
        if key is None:
            unmatched += 1
        else:
            originals[key] = line
            counts[key] = counts.get(key, 0) + 1
    rows = [b"%d %s\n" % (count, originals[key]) for key, count in counts.items()]
    return b"".join(rows) + b"unmatched %d\n" % unmatched


def cases():
    yield "empty", b""
    yield "demo", (HERE / "demo.txt").read_bytes()
    yield "columns", (HERE / "columns.txt").read_bytes()
    yield "fields", b"\n".join([
        b"a:1:2: E1234 x", b"b:1:2: E1234 x", b"a:2:2: E1234 x",
        b"a:1:2: W1234 x", b"a:1:2: E1234 y", b"a:1:2: E1234 x ",
        b"a:1:2: E1234  x", b"a:1:2: E1234 x", b"b:1:2: E1234 x",
        b"a:" + b"9" * 50 + b":" + b"8" * 50 + b": W0000 :",
    ])
    yield "malformed", b"\n".join([
        b"", b":1:2: E1234 x", b"a:b:1:2: E1234 x", b"a:0:2: E1234 x",
        b"a:1:0: E1234 x", b"a:1:02: E1234 x", b"a:-1:2: E1234 x",
        b"a:1:+2: E1234 x", b"a::2: E1234 x", b"a:1:: E1234 x",
        b"a:1:2:  E1234 x", b"a:1:2:\tE1234 x", b"a:1:2: E1234\tx",
        b"a:1:2: E1234 ", b"a:1:2: E1234", b"a:1:2: e1234 x",
        b"a:1:2: X1234 x", b"a:1:2: W12345 x", b"a:1:2: W123 x",
        b"a:1:2: W12x4 x",
    ])
    yield "full", b"".join((b"f:1:%d: W0099 " % col).ljust(160, b"x") + b"\n"
                           for col in range(1, 129))
    yield "line too long", b"x" * 161
    yield "too many lines", b"\n" * 129
    yield "non-ASCII", b"a:1:2: E1234 \xff"


def run(source, engine, data):
    command = [COMPILER, "run", source, "--engine", engine, "--grant", "input", "--grant", "out"]
    return subprocess.run(command, input=data, stdout=subprocess.PIPE, check=True).stdout


def change(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"expected one occurrence of {old!r}")
    return text.replace(old, new)


def check(tmp):
    source = MAIN.read_text()
    arity = tmp / "arity.vva"
    arity.write_text(change(source, "([EW][0-9]{4})", "(?:[EW][0-9]{4})"))
    result = subprocess.run([COMPILER, "check", arity], capture_output=True, text=True)
    if result.returncode <= 0 or "E_TYPE array pattern field count differs" not in result.stderr:
        raise AssertionError(f"expected a capture count error, got {result}")

    missing = tmp / "missing_col.vva"
    short = change(source, "[&'a str; 5]", "[&'a str; 4]")
    missing.write_text(change(short, "col.unwrap().as_str(),", ""))
    inputs = dict(cases())
    for engine in ("interpreter", "native"):
        for name, data in inputs.items():
            expected = oracle(data)
            actual = run(MAIN, engine, data)
            if actual != expected:
                raise AssertionError(f"{engine} {name}: expected {expected!r}, got {actual!r}")
        columns = inputs["columns"]
        collapsed = run(missing, engine, columns)
        if collapsed == oracle(columns) or collapsed != b"3 a.vva:5:1: E0042 stop\nunmatched 0\n":
            raise AssertionError(f"{engine} unexpected column control: {collapsed!r}")
        print(f"{engine}: {len(inputs)}/{len(inputs)} cases, missing column gave 3", flush=True)
    print("complete: both engines passed, both column controls differed, arity rejected with E_TYPE")


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        check(Path(folder))
