"""Independent workspace table. Each logical request also checks all open documents."""
from pathlib import Path
import tempfile


def snapshot(i, version, doc):
    tree = ",".join(str(row[0]) for row in doc.nodes)
    marks = ",".join(f"{name}:{a}{s}:{b}{t}" for name, ((a, s), (b, t)) in doc.marks.items())
    return f"{i} {version} {doc.current} {tree} {marks or '-'} x{doc.text.encode().hex()}"


class Family:
    def __init__(self, tree, files):
        self.tree = tree
        self.files = files
        self.docs = {}
        self.version = {}
        self.commands = ["workspace 1"]
        self.expected = []

    def key(self, i):
        return f"{i} {self.version[i]}"

    def check(self, command, answer, error=False):
        self.commands.extend([command, "family"])
        self.expected.append(("err " if error else "ok ") + str(answer))
        state = "|".join(snapshot(i, self.version[i], d) for i, d in self.docs.items())
        self.expected.append("ok " + (state or "-"))

    def open(self, name):
        i = len(self.version) + 1
        self.docs[i] = self.tree(self.files[name])
        self.version[i] = 0
        self.check("open " + name, i)

    def close(self, i):
        del self.docs[i]
        self.check("close " + self.key(i), i)

    def update(self, i, command=None):
        doc = self.docs[i]
        operation = command or f"do {self.key(i)} {doc.commands[-1]}"
        self.version[i] += 1
        self.check(operation, doc.expected[-1][3:])

    def copy(self, i, a, b, *sources):
        command = ("copy" if len(sources) == 1 else "join") + f" {self.key(i)} {a} {b}"
        text = ""
        for j, start, end in sources:
            command += f" {self.key(j)} {start} {end}"
            text += self.docs[j].text.encode()[start:end].decode()
        self.docs[i].batch([(a, b, text)])
        self.update(i, command)

    def run(self, suite, width=1, ir=None):
        with tempfile.TemporaryDirectory(dir=suite.root) as folder:
            root = Path(folder)
            source, dest = root / "source", root / "dest"
            source.mkdir()
            dest.mkdir()
            for key, value in self.files.items():
                (source / key).write_bytes(value.encode())
            script = ("\n".join(self.commands) + "\n").encode()
            suite.run(source, dest, script, self.expected, ir, width)
            assert not list(dest.iterdir())


def documents(suite, tree):
    f = Family(tree, {"a": "a😀b", "b": "abc\r\n", "c": "z", "d": "", "e": "one"})
    for name in "abc":
        f.open(name)
    f.check("open b", "open duplicate 2", True)
    for i in (1, 2):
        f.docs[i].mark("same", 1, "L", 1, "R")
        f.update(i)
    f.copy(2, 0, 1, (1, 1, 5))
    f.copy(2, 4, 6, (2, 0, 5))
    f.check("join 3 0 0 1 1 1 0 6 2 3 0 10", "join position 10", True)
    f.copy(3, 0, 1, (1, 0, 6), (2, 0, 11))
    f.check("snap 3 1", snapshot(3, 1, f.docs[3]))
    f.check("do 2 2 undo", "do version 2", True)
    f.docs[2].travel()
    f.update(2)
    f.copy(2, 0, 4, (3, 1, 5))
    f.docs[2].travel()
    f.update(2)
    f.docs[2].travel(3)
    f.update(2)
    f.close(1)
    f.open("a")
    f.check("do 1 1 edit 0 0 x41", "do document 1", True)
    f.open("d")
    f.check("open e", "open open 4", True)
    for width in (1, 2):
        f.run(suite, width)
    # Aggregate capacity is independent of open-count and per-file limits.
    with tempfile.TemporaryDirectory(dir=suite.root) as folder:
        root = Path(folder)
        dest = root / "out"
        dest.mkdir()
        for name in "abc":
            (root / name).write_bytes(b"x" * 65536)
        (root / "d").write_bytes(b"y")
        suite.run(root, dest, b"workspace 1\nopen a\nopen b\nopen c\nopen d\ndo 2 0 edit 0 0 x61\ndo 2 0 pos 65536\n",
                  ["ok 1", "ok 2", "ok 3", "err open aggregate 196609", "err do aggregate 65537", "ok 0 65536"])


def ranged(a, b, text, line=0):
    return {"range": {"start": {"line": line, "character": a},
                      "end": {"line": line, "character": b}}, "text": text}


def frame(version, changes, name="a", ascii_only=True):
    import json
    doc = {"uri": "file:///" + name, "version": version}
    obj = {"jsonrpc": "2.0", "method": "textDocument/didChange",
           "params": {"textDocument": doc, "contentChanges": changes}}
    body = json.dumps(obj, ensure_ascii=ascii_only, separators=(",", ":")).encode()
    return f"Content-Length: {len(body)}\r\n\r\n".encode() + body


def notify(f, version, changes, split=1, name=None, plain=False):
    from check import positions
    data = frame(version, changes, ascii_only=not plain)
    if name:
        f.files[name] = data.decode()
        command = f"receive {f.key(1)} {name}"
    else:
        command = f"notify {f.key(1)} x{data[:split].hex()} x{data[split:].hex()}"
    d = f.docs[1]
    parent = d.current
    for item in changes:
        start, end = 0, len(d.text.encode())
        if "range" in item:
            inverse = {pos: off for off, pos in positions(d.text).items()}

            def lookup(field):
                point = item["range"][field]
                return inverse[point["line"], point["character"]]

            start, end = lookup("start"), lookup("end")
        d.batch([(start, end, item["text"])])
        d.nodes.pop()
        d.current = parent
    d.commit()
    f.version[1] = version
    f.check(command, len(d.text.encode()))


def notifications(suite, tree):
    import shutil
    from check import HERE, emit
    f = Family(tree, {"a": "abc"})
    f.open("a")
    d = f.docs[1]
    d.mark("point", 0, "L", 2, "R")
    f.update(1)
    notify(f, 5, [{"text": '😀"\r\n\\\t\0é'}, ranged(1, 2, "界", 1)], name="wire")
    bad = frame(6, [ranged(0, 0, "X"), ranged(2, 3, "Y")])
    f.check("notify 1 5 x" + bad.hex(), "notify position 2", True)
    f.check("do 1 5 storage", "15 0 3 2 3")
    f.check("receive 1 5 wire", "receive version 5", True)
    f.check("notify 1 4 x00", "notify version 4", True)
    short = len(bad.split(b"\r\n\r\n")[1]) - 1
    f.check("notify 1 5 x" + bad[:-1].hex(), f"notify frame {short}", True)
    f.check("notify 1 5 x" + frame(6, [{"text": ""}], name="b").hex(), "notify uri 1", True)
    f.check("notify 1 5 x" + b"Content-Length: 2\r\n\r\n{}".hex(), "notify json 1", True)
    f.check("notify 1 5 x" + b"Content-Length: 65537\r\n\r\n".hex(), "notify frame 25", True)
    d.travel()
    f.update(1)
    d.travel(2)
    f.update(1)
    # Every short header split, plus a split inside the raw UTF-8 scalar.
    body = [{"text": "a😀"}]
    for split in range(frame(10, body).index(b"\r\n\r\n") + 5):
        notify(f, 10 + split, body, split=split)
    split = frame(100, body, ascii_only=False).index("😀".encode()) + 2
    notify(f, 100, body, split=split, plain=True)
    # Force every boundary of a short frame with one-byte fragments.
    wire = frame(101, body, ascii_only=False)
    notify(f, 101, body, plain=True)
    f.commands[-2] = "notify 1 100 " + " ".join(f"x{b:02x}" for b in wire)
    f.run(suite)

    folder = suite.root / "frozen"
    folder.mkdir()
    for file in HERE.glob("*.vva"):
        shutil.copy(file, folder)
    path = folder / "change.vva"
    text = path.read_text()
    original = "apply(doc, event.changes)?;"
    assert text.count(original) == 1
    path.write_text(text.replace(original, """let mut frozen = Vec::new();
        for change in event.changes {
            frozen.push(resolve(doc.history.text(), &doc.store, change)?);
        }
        doc.history.transaction(&mut doc.store, frozen)?;"""))
    mutant = emit(folder)
    for control in [True, False]:
        f = Family(tree, {"a": "abc"})
        f.open("a")
        changes = [ranged(1, 2, "Y")]
        if not control:
            changes.insert(0, ranged(0, 0, "X"))
        notify(f, 1, changes)
        assert f.docs[1].text == ("aYc" if control else "XYbc")
        f.run(suite)
        if control:
            f.run(suite, ir=mutant)
        else:
            try:
                f.run(suite, ir=mutant)
            except AssertionError as exc:
                assert exc.args == ((3, b"family", "ok 1 1 1 0,0 - x58596263", "ok 1 1 1 0,0 - x58615963"),), exc
                print(suite.engine, "single aYc both, successive XYbc, frozen XaYc", exc)
            else:
                raise AssertionError("frozen ranges survived")
