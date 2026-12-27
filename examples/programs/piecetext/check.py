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


class Tree(Session):
    """Full string and independent directed selection table per node."""

    def __init__(self, text):
        super().__init__(text)
        self.marks = {}
        self.current = 0
        self.nodes = [(0, text, {})]

    def commit(self):
        self.nodes.append((self.current, self.text, self.marks.copy()))
        self.current = len(self.nodes) - 1

    def travel(self, child=None):
        if child is None:
            self.current = self.nodes[self.current][0]
            cmd = "undo"
        else:
            assert self.nodes[child][0] == self.current
            self.current = child
            cmd = f"redo {child}"
        _, self.text, marks = self.nodes[self.current]
        self.marks = marks.copy()
        self.add(cmd, self.current)

    def mark(self, name, a, side, b, other):
        self.marks[name] = ((a, side), (b, other))
        self.commit()
        self.add(f"mark {name} {a} {side} {b} {other}", self.current)

    def unmark(self, name):
        del self.marks[name]
        self.commit()
        self.add(f"unmark {name}", self.current)

    def batch(self, edits, command=None):
        if not command:
            command = "batch " + " ".join(f"{a} {b} {encoded(t.encode())}" for a, b, t in edits)
        # Apply in reverse byte order to a whole string. Simulate deletion
        # and insertion separately at each step, snapping CRLF only at end.
        raw = self.text.encode()
        for a, b, text in sorted(edits, reverse=True):
            data = text.encode()
            raw = raw[:a] + data + raw[b:]

            def adjust(point):
                i, side = point
                if i >= b and b > a:
                    i += len(data) - (b - a)
                elif i > a and b == a:
                    i += len(data)
                elif i >= a:
                    i = a + (len(data) if side == "R" else 0)
                return i, side

            self.marks = {k: tuple(map(adjust, pair)) for k, pair in self.marks.items()}

        def snap(point):
            i, side = point
            if 0 < i < len(raw) and raw[i-1:i+1] == b"\r\n":
                i += 1 if side == "R" else -1
            return i, side

        self.marks = {k: tuple(map(snap, pair)) for k, pair in self.marks.items()}
        self.text = raw.decode()
        if edits:
            self.commit()
        self.add(command, len(raw))

    def replace(self, pattern, new):
        raw = self.text.encode()
        needle = pattern.encode()
        at = 0
        changes = []
        while (start := raw.find(needle, at)) != -1:
            at = start + len(needle)
            changes.append((start, at, new))
        self.batch(changes, f"replace {encoded(needle)} {encoded(new.encode())}")

    def state(self):
        self.export()
        parents = ",".join(str(n[0]) for n in self.nodes)
        self.add("tree", f"{self.current} {parents}")
        children = [str(i) for i, node in enumerate(self.nodes) if i and node[0] == self.current]
        self.add("children", ",".join(children) or "-")
        description = [f"{name}:{a}{s}:{b}{t}" for name, ((a, s), (b, t)) in self.marks.items()]
        self.add("marks", ",".join(description) or "-")
        coords = positions(self.text)
        for name, ((a, _), (b, _)) in self.marks.items():
            numbers = " ".join(map(str, (*coords[a], *coords[b])))
            data = self.text.encode()[min(a, b):max(a, b)]
            self.add("resolve " + name, numbers + " " + encoded(data))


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

    def changes(self):
        initial = "a😀bcde\rZ\n"
        s = Tree(initial)
        s.reject("undo", "root", 0)
        s.mark("caret", 5, "L", 5, "R")
        s.mark("diagnostic", 8, "R", 6, "L")
        s.state()
        s.batch([(7, 9, "π"), (1, 5, "T"), (5, 5, "😀")])
        s.state()
        s.travel()
        s.state()
        s.mark("caret", 1, "R", 1, "R")
        s.state()
        s.travel()
        s.state()
        s.reject("redo 1", "child", 1)
        s.reject("batch 0 1 x41 6 9 x 10 90 x62", "position", 90)
        s.reject("batch 0 6 x 5 9 x", "overlap", 5)
        s.reject("batch 0 0 x41 0 0 x42", "overlap", 0)
        s.reject("batch 0 1 x41 6 8 xgg", "syntax", 6)
        s.reject("mark bad 0 L 2 R", "position", 2)
        s.state()
        s.travel(3)
        s.state()
        s.travel()
        s.travel(4)
        s.unmark("caret")
        s.reject("resolve caret", "missing", 1)
        s.state()
        self.case(initial, s)
        initial = "aaaaa\rX\naaaa"
        s = Tree(initial)
        s.mark("inside", 1, "L", 1, "R")
        s.mark("between", 6, "L", 7, "R")
        s.batch([(6, 7, "")])
        s.state()
        s.reject("replace x0a x", "position", 6)
        s.find("aaa")
        s.replace("aa", "aaa")
        s.state()
        s.replace("missing", "b")
        s.state()
        s.travel()
        s.state()
        s.travel(4)
        s.state()
        self.case(initial, s)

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
    parser.add_argument("--through", type=int, required=True, choices=range(1, 4))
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
        if args.through >= 3:
            suite.changes()
        print(f"PASS {args.engine} through {args.through}: {suite.runs} sessions, {suite.rows} replies")


if __name__ == "__main__":
    main()
