"""Differential checks for recorded Piece Text sessions. Run from repository root."""
import argparse
import hashlib
import os
import random
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
WORK = Path("target/piecetext").resolve()
COMPILER = Path(os.environ["VALVALIA_COMPILER"]).resolve()


def invoke(*args, data=b"", success=True):
    command = ["nice", "-n", "19", "ionice", "-c", "3", COMPILER, *args]
    proc = subprocess.run(command, input=data, capture_output=True, timeout=220)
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

    def walk(self):
        text = self.text
        breaks = text.count("\r") + text.count("\n") - text.count("\r\n")
        self.add("walk", f"{len(text.encode())} {len(text)} {breaks}")

    def line(self, line):
        points = positions(self.text)
        raw = self.text.encode()
        offsets = [k for k, (n, _) in points.items() if n == line]
        start, end = min(offsets), max(offsets)
        last = next((k for k in points if k > end), len(raw))
        units = points[end][1]
        self.add(f"line {line}", f"{start} {end} {last} {units} "
                 f"{encoded(raw[start:end])} {encoded(raw[end:last])}")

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

    def resolve(self, name):
        (a, _), (b, _) = self.marks[name]
        coords = positions(self.text)
        numbers = " ".join(map(str, (*coords[a], *coords[b])))
        data = self.text.encode()[min(a, b):max(a, b)]
        self.add("resolve " + name, numbers + " " + encoded(data))

    def state(self):
        self.export()
        parents = ",".join(str(n[0]) for n in self.nodes)
        self.add("tree", f"{self.current} {parents}")
        children = [str(i) for i, node in enumerate(self.nodes) if i and node[0] == self.current]
        self.add("children", ",".join(children) or "-")
        description = [f"{name}:{a}{s}:{b}{t}" for name, ((a, s), (b, t)) in self.marks.items()]
        self.add("marks", ",".join(description) or "-")
        for name in self.marks:
            self.resolve(name)


class Suite:
    def __init__(self, root, engine):
        self.root = root
        self.engine = engine
        self.ir = emit(HERE)
        self.runs = 0
        self.rows = 0

    def run(self, source, dest, script, expected, ir=None, width=1, retired=()):
        before = {p.name: p.read_bytes() for p in source.iterdir() if p.is_file()}
        existing = {p.name: p.read_bytes() for p in dest.iterdir() if p.name not in retired}
        reply = invoke("run", ir or self.ir, "--engine", self.engine,
                       "--grant", f"source={source}", "--grant", f"dest={dest}",
                       "--grant", "input", "--grant", "out", "--grant", f"threads={width}", data=script)
        assert before == {p.name: p.read_bytes() for p in source.iterdir() if p.is_file()}
        for name, content in existing.items():
            assert (dest / name).read_bytes() == content
        actual = reply.splitlines()
        assert len(actual) == len(expected), (len(expected), len(actual), actual[-1:])
        for i, (want, got) in enumerate(zip(expected, actual)):
            if want != got:
                lines = script.splitlines()
                command = lines[min(i + 1, len(lines) - 1)][:100]
                raise AssertionError((i, command, want[:200], got[:200]))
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
        s.add("edit 0 0 x61", 65537)
        s.add("undo", 0)
        s.add("stats", "65536 65536 0 16 1")
        s.reject("select" + " 0 65536" * 17, "selection", 17 * 65536)
        self.case(s.text, s)

    def large(self):
        s = Session("b" * 65537)
        s.add("stats", "65537 65537 0 17 2")
        self.case(s.text, s)
        # The CR ends a full block and the scalar straddles a physical read.
        raw = bytearray(b"a" * 131072)
        raw[65535:65537] = b"\r\n"
        raw[69630:69634] = "😀".encode()
        initial = raw.decode()
        s = Session(initial)
        s.add("stats", "131072 131069 1 33 3")
        s.reject("edit 0 0 x61", "size", 131073)
        s.add("edit 72000 72001 x62", 131072)
        s.add("shared", 1)
        s.add("rescored", 2)
        s.reject("pos 65536", "position", 65536)
        s.reject("pos 69631", "position", 69631)
        s.reject("at 1 4094", "position", 4094)
        raw[72000] = 98
        seams = [*range(4096, 65536, 4096), 65535, 65537, 69630, 69634,
                 *range(73726, len(raw), 4096), 72000, 72001, len(raw)]
        for offset in seams:
            parts = raw[:offset].decode().split("\r\n")
            line = len(parts) - 1
            column = len(parts[-1].encode("utf-16-le")) // 2
            s.add(f"pos {offset}", f"{line} {column}")
            s.add(f"at {line} {column}", offset)
        self.case(initial, s)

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

    def sharing(self):
        # Put CR and LF on either side of the first full-block boundary.
        initial = "a" * 48
        s = Tree(initial)
        data = "b" * 15 + "\r\n" + "d" * 31
        s.batch([(i, i + 1, text) for i, text in enumerate(data)])
        s.add("stats", "48 48 1 48 3")
        s.add("shared", 0)
        s.add("pos 17", "1 0")
        s.line(1)
        s.walk()
        # A replacement shifts the byte and scalar prefixes of two whole
        # retained blocks. The first retained block starts with LF.
        s.batch([(0, 1, "😀e")])
        s.add("shared", 2)
        s.add("pos 21", "1 0")
        s.add("stats", "52 49 1 48 3")
        s.walk()
        s.state()
        s.batch([(52, 52, "!")])
        s.add("shared", 2)
        s.add("stats", "53 50 1 49 4")
        s.state()
        s.add("compact", 1)
        s.add("shared", 0)
        s.add("audit", len(s.nodes))
        s.travel()
        s.state()
        s.travel()
        s.state()
        self.case(initial, s)

    def compact(self):
        initial = "a\rb"
        s = Tree(initial)
        s.mark("cr", 1, "L", 2, "R")
        s.batch([(2, 2, "\n")])
        s.state()
        s.reject("batch 0 0 x41 1 2 x", "position", 2)
        s.add("storage", "1 0 2 2 3")
        s.add("compact", 1)
        s.add("storage", "1 4 3 3 3")
        s.walk()
        s.add("stats", "4 4 1 1 1")
        s.state()
        s.travel()
        s.state()
        s.travel(2)
        s.state()
        s.batch([(0, 4, "")])
        s.add("compact", 0)
        s.walk()
        s.state()
        s.add("audit", len(s.nodes))
        self.case(initial, s)

    def integration(self):
        initial = "A😀\r\nβ\rZ\n"
        s = Tree(initial)
        for i in range(4):
            s.line(i)
        s.reject("line 4", "position", 4)
        s.add("find16 xf09f98800d0aceb2", "0:1-1:1")
        s.reject("find16 x0a", "position", 6)
        s.reject("type x31", "missing", 0)
        s.mark("one", 1, "L", 5, "R")
        s.commands[-1] = "mark16 one 0 1 L 0 3 R"
        s.mark("two", 9, "R", 7, "L")
        s.commands[-1] = "mark16 two 1 1 R 1 0 L"
        s.reject("batch16 1 0 1 1 x 0 1 0 2 x", "position", 2)
        s.state()
        s.batch([(7, 9, "之"), (1, 5, "0")], "batch16 1 0 1 1 xe4b98b 0 1 0 3 x30")
        s.state()
        s.line(0)
        s.line(1)
        s.travel()
        s.batch([(1, 5, "✨"), (7, 9, "✨")], "type xe29ca8")
        s.state()
        s.add("find16 xe29ca8", "0:1-0:2,1:0-1:1")
        s.add("compact", 1)
        s.add("audit", len(s.nodes))
        self.case(initial, s)

    def seeded(self):
        rng = random.Random(422030)
        initial = "é\r\n😀☃\naaaa\r"
        s = Tree(initial)
        s.mark("selection", 0, "L", len(initial.encode()), "R")
        s.mark("cursor", 5, "R", 5, "L")
        choices = ["", "a", "ab", "🦉", "\r", "\n", "\r\n", "β", "\0", "é"]
        for step in range(26):
            points = list(positions(s.text))
            i = rng.randrange(len(points))
            j = min(len(points) - 1, i + rng.randrange(3))
            s.batch([(points[i], points[j], rng.choice(choices))])
            s.state()
            s.walk()
            s.find(rng.choice(["a", "aa", "β", "\0", "\r\n"]))
            if step in (4, 13, 20):
                s.add("compact", int(bool(s.text)))
            if step in (9, 17):
                s.travel()
                s.state()
        s.add("audit", len(s.nodes))
        assert len(s.commands) <= 256
        self.case(initial, s)

    def limits(self):
        s = Session("a" * 128)
        # The same 128 original matches feed two different history branches.
        for b in ["62", "63"]:
            s.add("replace x61 x" + b * 512, 65536)
            if b == "62":
                s.add("undo", 0)
        s.reject("edit 0 1 x64", "pool", 131073)
        s.add("storage", "131072 0 257 3 3")
        s.add("stats", "65536 65536 0 128 8")
        s.add("select 0 1 65535 65536", "x63,x63")
        s.add("tree", "2 0,0,0")
        s.add("undo", 0)
        s.add("redo 1", 1)
        s.add("select 0 1 65535 65536", "x62,x62")
        self.case(s.text, s)
        s = Session("")
        for _ in range(256):
            s.export()
        s.commands.append("save forbidden")
        s.expected.append("err limit")
        self.case("", s)

    def save(self):
        source = self.root / "stable"
        source.mkdir()
        dest = self.root / "exclusive"
        dest.mkdir()
        reopen = self.root / "fresh"
        reopen.mkdir()
        initial = "A\r\n😀\ré\n\0"
        (source / "old").write_bytes(initial.encode())
        (dest / "taken").write_bytes(b"prior\0contents")
        for name, reason, pos in [("taken", "create", 17), ("../bad", "name", 1)]:
            self.run(source, dest, f"old\nsave {name}\n".encode(), [f"err save {reason} {pos}"])
            assert sorted(p.name for p in dest.iterdir()) == ["taken"]
        s = Tree(initial)
        s.batch([(3, 7, "🦉"), (0, 1, "β")])
        s.add("save new", len(s.text.encode()))
        script = "\n".join(["old", *s.commands, ""]).encode()
        self.run(source, dest, script, s.expected)
        assert (dest / "new").read_bytes() == s.text.encode()
        self.run(source, dest, b"old\nsave new\n", ["err save create 17"])
        check = Session(s.text)
        check.inspect()
        self.run(dest, reopen, "\n".join(["new", *check.commands, ""]).encode(), check.expected)
        assert not list(reopen.iterdir())

    def examples(self):
        fixtures = HERE / "fixtures"
        dest = self.root / "demo"
        dest.mkdir()
        initial = (fixtures / "mixed.txt").read_bytes().decode()
        s = Tree(initial)
        s.add("starts", "0,12,15,17")
        s.add("pos 7", "0 4")
        s.add("at 0 4", "7")
        s.add("select 0 1 1 7", "x41,xc3a9f09f9880")
        s.export()
        s.batch([(1, 3, "+")], "edit 1 3 x2b")
        s.find("A+😀")
        s.add("stats", "16 11 3 3 1")
        s.export()
        s.mark("issue", 0, "L", 6, "R")
        s.batch([(0, 1, "B"), (2, 6, "a")])
        s.resolve("issue")
        s.travel()
        s.resolve("issue")
        s.add("tree", "2 0,0,1,2")
        s.travel(3)
        s.line(0)
        s.add("compact", 1)
        s.walk()
        s.add("audit", len(s.nodes))
        s.add("save edited.txt", len(s.text.encode()))
        self.example(dest, s, "mixed.txt", "demo.txt", "edited.txt")
        initial = (fixtures / "hello.vva").read_text()
        s = Tree(initial)
        s.mark("greeting", 89, "L", 108, "R")
        s.batch([(100, 108, "vénus"), (89, 94, "Héllo")])
        s.resolve("greeting")
        s.walk()
        s.add("compact", 1)
        s.add("audit", len(s.nodes))
        s.add("save edited.vva", len(s.text.encode()))
        s.travel()
        s.resolve("greeting")
        s.travel(2)
        s.export()
        self.example(dest, s, "hello.vva", "source.txt", "edited.vva")

    def example(self, dest, session, name, commands, saved):
        script = (HERE / commands).read_bytes()
        assert script == "\n".join([name, *session.commands, ""]).encode()
        self.run(HERE / "fixtures", dest, script, session.expected)
        assert (dest / saved).read_bytes() == session.text.encode()

    def read(self, name):
        if name in ("mixed", "empty", "unicode"):
            text = {"mixed": lambda: (HERE / "fixtures/mixed.txt").read_bytes().decode(),
                    "empty": lambda: "", "unicode": lambda: "\0𐐀\r\r\n\n界\r"}[name]()
            session = Session(text)
            session.inspect()
            self.case(text, session)
            return
        with tempfile.TemporaryDirectory(dir=self.root) as temp:
            source, dest = Path(temp) / "input", Path(temp) / "output"
            source.mkdir()
            dest.mkdir()
            if name == "bad":
                (source / "bad").write_bytes(b"\xed\xa0\x80")
            if name == "large":
                (source / "large").write_bytes(b"b" * 131073)
            if name == "dir":
                (source / "dir").mkdir()
            reason = {"bad": "utf8", "dir": "open", "large": "size", "../bad": "name"}[name]
            self.run(source, dest, (name + "\n").encode(), ["err " + reason])


def brand_control(engine, root):
    brand = root / "brand"
    brand.mkdir()
    twin = (HERE / "brand.txt").read_text()
    path = brand / "main.vva"
    path.write_text(twin)
    invoke("run", emit(brand), "--engine", engine)
    path.write_text(twin.replace("read(&a, local)", "read(&a, foreign)"))
    diagnostic = invoke("check", path, success=False)
    assert "main.vva:12:16: E_BRAND foreign arena handle" in diagnostic, diagnostic
    print(engine, diagnostic.splitlines()[0])


# Each ID owns one case or one indivisible scenario with its controls.
CASES = [
    "contracts read.mixed read.empty read.unicode read.bad read.dir read.large read.parent",
    "pieces correction", "changes", "sharing compact integration seeded save examples limits",
    "large", "brand family.documents", "family.notifications", "peer.check_peer",
    "family.reclaim", "restart.reopen", "family.multi", "restart.diff",
    "review.hunk_checks", "review.borrowed", "review.subsets", "review.merges",
    "review.paired", "review.patches", "review.budgets", "review.generations",
    "review.writers", "review.search", "review.resume_review", "review.workspace_edits",
    "review.offer", "review.bounded_plans", "inventory",
    "continuation.sparse",
    "continuation.budget",
    "continuation.projection",
    "continuation.shared",
    "continuation.resolvers",
    "continuation.cursor",
    "continuation.conversion",
    "continuation.alternatives",
    "continuation.sealed",
    "continuation.contracts",
    "continuation.rename",
    "continuation.recover_move",
    "continuation.move_budget",
    "swaps.plan",
    "swaps.recover",
    "probes.slices",
    "probes.results",
    "probes.exits",
    "joined.selection",
    "joined.pages",
    "joined.parallel",
    "timing.scale",
    "timing.phases",
    "timing.reduction",
    "timing.prediction",
    "timing.alternate",
]
SAMPLE = ("read.mixed", "read.empty", "read.bad")


def selected(stage, through):
    if stage:
        return list(dict.fromkeys([*SAMPLE, *CASES[stage - 1].split()]))
    return " ".join(CASES[:through]).split()


def account(expected, done):
    if set(expected) != set(done) or len(set(done)) != len(done):
        raise AssertionError((set(expected) - set(done), set(done) - set(expected), len(done)))


def inventory():
    # Freeze the inherited and continuation inventory independently of selection.
    assert hashlib.sha256("\n".join(CASES[:40]).encode()).hexdigest() == (
        "a84d1bfb3122903fd5c5e6403e01c5b628234658d7d81101834cde2f12f84c61")
    assert hashlib.sha256("\n".join(CASES[:53]).encode()).hexdigest() == (
        "138f3599c96fa22a1be314e970cc56fc4d0bdd0a0d04c1070ae7548dd25c6542")
    full = selected(None, len(CASES))
    assert len(full) == len(set(full)) and set(SAMPLE) <= set(full)
    prior = []
    for n, group in enumerate(CASES, 1):
        ids = group.split()
        assert ids
        account([*SAMPLE, *ids], selected(n, None))
        prior.extend(ids)
        account(prior, selected(None, n))
    try:
        account(full, full[1:])
    except AssertionError as exc:
        assert exc.args[0][0] == {"contracts"}
    else:
        raise AssertionError("missing control escaped accounting")


def run_case(case, suite):
    if case == "contracts":
        contracts(suite.engine, suite.root)
    elif case == "brand":
        brand_control(suite.engine, suite.root)
    elif case == "inventory":
        inventory()
    elif case.startswith("read."):
        suite.read("../bad" if case == "read.parent" else case[5:])
    elif "." in case:
        module, name = case.split(".")
        getattr(__import__(module), name)(suite, Tree)
    else:
        getattr(suite, case)()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    mode = parser.add_mutually_exclusive_group(required=True)
    for flag in ["--stage", "--through"]:
        mode.add_argument(flag, type=int, choices=range(1, len(CASES) + 1))
    args = parser.parse_args()
    expected = selected(args.stage, args.through)
    done = []
    scope = f"{args.engine} " + (f"stage {args.stage}" if args.stage else f"through {args.through}")
    WORK.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK) as temp:
        suite = None
        try:
            suite = Suite(Path(temp), args.engine)
            for case in expected:
                run_case(case, suite)
                done.append(case)
            account(expected, done)
        except Exception as exc:
            print(f"FAILED {scope}, completed {len(done)}/{len(expected)}, "
                  f"{suite.rows if suite else 0} replies, missing {set(expected)-set(done)}, {exc}", flush=True)
            raise
        print(f"PASS {scope}, complete {len(done)}/{len(expected)} IDs {','.join(done)}, "
              f"{suite.runs} sessions, {suite.rows} replies")


if __name__ == "__main__":
    main()
