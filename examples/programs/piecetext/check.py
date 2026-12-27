"""Differential checks for recorded Piece Text sessions. Run from repository root."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
WORK = Path("target/piecetext").resolve()
COMPILER = Path(os.environ["VALVALIA_COMPILER"]).resolve()


def invoke(*args, data=b"", success=True):
    command = ["nice", "-n", "19", "ionice", "-c", "3", COMPILER, *args]
    proc = subprocess.run(command, input=data, capture_output=True, timeout=55)
    if (proc.returncode == 0) != success:
        raise AssertionError((command, proc.returncode, proc.stdout[-500:], proc.stderr[-3000:]))
    return (proc.stdout if success else proc.stdout + proc.stderr).decode()


def emit(folder, entry="main.vva"):
    # Bind reuse across the two sequential engine runs to all source bytes
    # and the actual compiler. Publish only a successful, closed artifact.
    key = hashlib.sha256(COMPILER.read_bytes())
    key.update(entry.encode())
    for source in sorted(folder.glob("*.vva")):
        key.update(source.name.encode())
        key.update(hashlib.sha256(source.read_bytes()).digest())
    path = WORK / (key.hexdigest() + ".vvair")
    if not path.exists():
        with tempfile.TemporaryDirectory(dir=WORK) as build:
            temp = Path(build) / "checked.vvair"
            invoke("ir", folder / entry, "-o", temp)
            temp.replace(path)
    return path


def contracts(engine, root):
    controls = root / "controls"
    controls.mkdir()
    shutil.copy(HERE / "utf8.vva", controls)
    code = """mod utf8;
pub fn main() {
    let data = [65u8, 66u8];
    let value = utf8::take(&data, 2);
    assert_eq!(value.len(), 2usize);
}
"""
    path = controls / "main.vva"
    path.write_text(code)
    invoke("run", emit(controls), "--engine", engine)
    path.write_text(code.replace("data, 2", "data, 3"))
    diagnostic = invoke("check", path, success=False)
    assert "main.vva:4:17: E_CONTRACT" in diagnostic and "arg1 <= arg0.len()" in diagnostic, diagnostic
    print(engine, "exact fit 2/2 accepted, 3/2", diagnostic.splitlines()[0])


def encoded(data):
    return "x" + data.hex()


def positions(text):
    # Enumerate code point boundaries in a Python string. Derive coordinates
    # from the entire prefix, independently of all piece and metric handling.
    result = {}
    for i in range(len(text) + 1):
        if 0 < i < len(text) and text[i-1:i+1] == "\r\n":
            continue
        prefix = text[:i]
        lines = prefix.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        result[len(prefix.encode())] = len(lines) - 1, len(lines[-1].encode("utf-16-le")) // 2
    return result


class Session:
    def __init__(self, text):
        self.text = text
        self.commands = []
        self.expected = []

    def add(self, command, answer):
        self.commands.append(command)
        self.expected.append("ok " + str(answer))

    def reject(self, command, reason, at):
        self.commands.append(command)
        self.expected.append(f"err {command.split()[0]} {reason} {at}")

    def export(self):
        self.add("export", encoded(self.text.encode()))

    def edit(self, a, b, text):
        raw = self.text.encode()
        assert a in positions(self.text) and b in positions(self.text) and a <= b
        result = raw[:a] + text.encode() + raw[b:]
        self.text = result.decode()
        self.add(f"edit {a} {b} {encoded(text.encode())}", len(result))

    def find(self, needle, window=None):
        raw = self.text.encode()
        command = "find " + encoded(needle.encode())
        if window:
            command += " %d %d" % window
        low, high = window or (0, len(raw))
        hits = [str(i) for i in range(low, high) if raw.startswith(needle.encode(), i, high)]
        self.add(command, ",".join(hits) or "-")

    def inspect(self):
        raw = self.text.encode()
        points = positions(self.text)
        inverse = {v: k for k, v in points.items()}
        starts = [i for i, (_, col) in points.items() if col == 0]
        self.add("starts", ",".join(map(str, starts)))
        self.export()
        for i in range(len(raw) + 2):
            if i in points:
                line, col = points[i]
                self.add(f"pos {i}", f"{line} {col}")
                self.add(f"select 0 {i} {i} {len(raw)}", f"{encoded(raw[:i])},{encoded(raw[i:])}")
            else:
                self.reject(f"pos {i}", "position", i)
                self.reject(f"select 0 {i}", "position", i)
        for line in range(len(starts)):
            last = max(c for l, c in inverse if l == line)
            for col in range(last + 2):
                cmd = f"at {line} {col}"
                if (line, col) in inverse:
                    self.add(cmd, inverse[line, col])
                else:
                    self.reject(cmd, "position", col)
        self.reject(f"at {len(starts)} 0", "position", len(starts))


class Suite:
    def __init__(self, root, engine):
        self.root = root
        self.engine = engine
        self.ir = emit(HERE)
        self.runs = 0
        self.rows = 0

    def run(self, source, dest, script, expected, ir=None):
        before = {p.name: p.read_bytes() for p in source.iterdir() if p.is_file()}
        existing = {p.name: p.read_bytes() for p in dest.iterdir()}
        reply = invoke("run", ir or self.ir, "--engine", self.engine,
                       "--grant", f"source={source}", "--grant", f"dest={dest}",
                       "--grant", "input", "--grant", "out", data=script)
        assert before == {p.name: p.read_bytes() for p in source.iterdir() if p.is_file()}
        for name, content in existing.items():
            assert (dest / name).read_bytes() == content
        actual = reply.splitlines()
        for i, (want, got) in enumerate(zip(expected, actual)):
            if want != got:
                command = script.splitlines()[i+1][:100]
                raise AssertionError((i, command, want[:200], got[:200]))
        assert len(actual) == len(expected), (len(expected), len(actual), actual[-1:])
        self.runs += 1
        self.rows += len(actual)

    def case(self, initial, session):
        with tempfile.TemporaryDirectory(dir=self.root) as temp:
            source = Path(temp) / "input"
            dest = Path(temp) / "output"
            source.mkdir()
            dest.mkdir()
            (source / "sample").write_bytes(initial.encode())
            script = "\n".join(["sample", *session.commands, ""]).encode()
            self.run(source, dest, script, session.expected)
            assert not list(dest.iterdir())

    def correction(self):
        folder = self.root / "wrong"
        folder.mkdir()
        for file in HERE.glob("*.vva"):
            shutil.copy(file, folder)
        breaks = folder / "breaks.vva"
        text = breaks.read_text()
        line = "let paired = left.ends_cr && right.starts_lf;"
        assert text.count(line) == 1
        breaks.write_text(text.replace(line, "let paired = false;"))
        mutant = emit(folder)
        source, dest = folder / "input", folder / "output"
        source.mkdir()
        dest.mkdir()
        (source / "sample").write_bytes(b"a\rb")
        script = b"sample\nedit 2 2 x0a\nstats\npos 3\nexport\n"
        oracle = ["ok 4", "ok 4 4 1 3 1", "ok 1 0", "ok x610d0a62"]
        self.run(source, dest, script, oracle)
        try:
            self.run(source, dest, script, oracle, mutant)
        except AssertionError as exc:
            assert exc.args == ((1, b"stats", "ok 4 4 1 3 1", "ok 4 4 2 3 1"),), exc
            print(self.engine, "before compaction, CRLF mutation caught", exc)
        else:
            raise AssertionError("mutant survived")

    def pieces(self):
        s = Session("ab")
        s.edit(1, 1, "😀")
        s.find("a😀b")
        s.add("select 0 6 1 6", "x61f09f988062,xf09f988062")
        s.reject("edit 2 5 x", "position", 2)
        s.reject("edit 5 1 x", "order", 1)
        s.reject("edit 1 1 xc080", "utf8", 3)
        s.reject("find x", "empty", 1)
        s.inspect()
        s.edit(1, 5, "")
        s.add("stats", "2 2 0 1 1")
        s.edit(0, 2, "aaaaa")
        s.find("aaa")
        s.find("aaa", (1, 4))
        s.find("b")
        s.export()
        self.case("ab", s)
        initial = "abcdef" * 6
        s = Session(initial)
        for i in range(1, 34, 2):
            s.edit(i, i, "Z")
            s.export()
            s.find("Z")
        s.add("stats", "53 53 0 35 3")
        for i in reversed(range(1, 34, 2)):
            s.edit(i, i + 1, "")
            s.export()
            s.find("Z")
        s.add("stats", "36 36 0 1 1")
        self.case(initial, s)
        s = Session("a\rb")
        s.edit(2, 2, "\n")
        s.inspect()
        s.reject("edit 2 2 x61", "position", 2)
        s.edit(1, 3, "é\0")
        s.inspect()
        self.case("a\rb", s)
        s = Session("a" * 65536)
        s.reject("edit 0 0 x61", "size", 65537)
        s.add("stats", "65536 65536 0 1 1")
        self.case(s.text, s)

    def read(self):
        for text in [(HERE / "fixtures/mixed.txt").read_bytes().decode(), "", "\0𐐀\r\r\n\n界\r"]:
            s = Session(text)
            s.inspect()
            self.case(text, s)
        source = self.root / "invalid"
        source.mkdir()
        dest = self.root / "unused"
        dest.mkdir()
        (source / "bad").write_bytes(b"\xed\xa0\x80")
        (source / "large").write_bytes(b"b" * 65537)
        (source / "dir").mkdir()
        for name, reason in [("bad", "utf8"), ("dir", "open"), ("large", "size"), ("../bad", "name")]:
            self.run(source, dest, (name + "\n").encode(), ["err " + reason])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, required=True, choices=range(1, 3))
    args = parser.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK) as temp:
        root = Path(temp)
        contracts(args.engine, root)
        suite = Suite(root, args.engine)
        suite.read()
        if args.through >= 2:
            suite.pieces()
            suite.correction()
        print(f"PASS {args.engine} through {args.through}: {suite.runs} sessions, {suite.rows} replies")


if __name__ == "__main__":
    main()
