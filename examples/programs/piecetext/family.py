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
