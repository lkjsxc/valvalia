"""Independent Tree Image model, wire reader and two-engine checks."""
import argparse
from collections import Counter
from copy import deepcopy
from dataclasses import dataclass, field
import hashlib
import os
from pathlib import Path
import struct
import subprocess
import tempfile

HERE = Path(__file__).parent
TARGET = Path("target/treeimage")
IMAGE = "tree.img"
BLOCK = 256
HOLE = 255
COMPILER = os.environ["VALVALIA_COMPILER"]


def digest(data):
    h = 2166136261
    for byte in data:
        h = (h ^ byte) * 16777619 & 0xffffffff
    return h


def checked_ir(source):
    # Only reuse this compiler's output for the same complete source tree.
    h = hashlib.sha256(Path(COMPILER).read_bytes())
    for path in sorted(source.parent.glob("*.vva")):
        h.update(str(path.resolve()).encode() + b"\0")
        h.update(hashlib.sha256(path.read_bytes()).digest())
    ir = TARGET / (h.hexdigest() + ".vvair")
    if not ir.exists():
        with tempfile.TemporaryDirectory(dir=TARGET) as work:
            tmp = Path(work) / "app.vvair"
            subprocess.run([COMPILER, "ir", source, "-o", tmp], check=True, timeout=55)
            tmp.replace(ir)
    return ir


@dataclass
class Root:
    generation: int = 1
    paths: dict = field(default_factory=dict)
    data: dict = field(default_factory=dict)
    pages: dict = field(default_factory=dict)


class Model:
    def __init__(self, tree):
        self.next_id = 1
        self.roots = {"live": Root()}
        self.generation = 1
        for name, data in tree.items():
            if data is None:
                self.live.paths[name] = 0
            else:
                inode = self.new(name)
                self.live.data[inode] = data
                for _ in range(0, len(data), BLOCK):
                    self.live.pages[inode].append(self.free())

    @property
    def live(self):
        return self.roots["live"]

    def new(self, name):
        inode = self.next_id
        self.next_id += 1
        self.live.paths[name] = inode
        self.live.data[inode] = b""
        self.live.pages[inode] = []
        return inode

    def owners(self):
        return Counter(p for root in self.roots.values()
                       for inode in set(root.paths.values()) - {0}
                       for p in root.pages[inode] if p != HOLE)

    def free(self):
        used = self.owners()
        return next(i for i in range(128) if i not in used)


class Wire:
    def __init__(self, raw, model):
        self.raw = raw
        self.at = 0
        self.entries = {}
        self.inodes = {}
        magic, version, gen, size, roots, next_id, meta, data = struct.unpack_from("<4s7I", raw)
        self.base = size + 32
        assert (magic, version, gen, roots, next_id) == (
            b"TREE", 1, model.generation, len(model.roots), model.next_id)
        assert len(raw) == self.base + 32768
        assert digest(raw[:24] + bytes(4) + raw[28:self.base]) == meta
        assert digest(raw[self.base:]) == data
        assert int.from_bytes(raw[32:48], "little") == sum(1 << n for n in model.owners())
        self.at = 48
        pool = bytearray(32768)
        seen = set()
        for _ in range(roots):
            label = self.name()
            assert label not in seen
            seen.add(label)
            root = model.roots[label]
            assert self.word() == root.generation
            edges, count = self.word(), self.word()
            assert (edges, count) == (len(root.paths), len(root.data))
            names = {}
            for index in range(1, edges + 1):
                offset = self.at
                names[index] = self.word(), self.word(), self.name(), offset
            paths = {}
            for i, (parent, inode, name, offset) in names.items():
                parts = [name]
                while parent:
                    parent, kind, part, _ = names[parent]
                    assert kind == 0 and len(parts) < 4
                    parts.insert(0, part)
                path = "/".join(parts)
                assert path not in paths
                paths[path] = inode
                self.entries[label, path] = offset
            assert paths == root.paths, (paths, root.paths)
            links = Counter(paths.values())
            for _ in range(count):
                pos = self.at
                inode, length, nlink, n = [self.word() for _ in range(4)]
                assert (label, inode) not in self.inodes
                self.inodes[label, inode] = pos
                assert (length, nlink, n) == (
                    len(root.data[inode]), links[inode], (length + 255) // 256)
                slots = list(raw[self.at:self.at + n])
                self.at += n
                assert slots == root.pages[inode], (slots, root.pages[inode])
                for j, slot in enumerate(slots):
                    chunk = root.data[inode][256*j:256*j+256].ljust(256, b"\0")
                    if slot == HOLE:
                        assert chunk == bytes(256)
                    else:
                        assert 0 <= slot < 128
                        start = 256 * slot
                        assert raw[self.base+start:self.base+start+256] == chunk
                        pool[start:start+256] = chunk
        assert self.at == self.base
        assert pool == raw[self.base:]

    def word(self):
        n, = struct.unpack_from("<I", self.raw, self.at)
        self.at += 4
        return n

    def name(self):
        n = self.word()
        self.at += n
        return self.raw[self.at-n:self.at].decode("ascii")


class Suite:
    def __init__(self, engine, work):
        self.engine = engine
        self.work = work
        self.ir = checked_ir(HERE / "main.vva")
        self.results = 0
        self.completed = 0

    def folder(self):
        return Path(tempfile.mkdtemp(dir=self.work))

    def invoke(self, src, command, expected, publish=False, dest=None):
        dest = dest or self.folder()
        before = {p: p.read_bytes() for p in src.rglob("*") if p.is_file()}
        prior = {p: p.read_bytes() for p in dest.iterdir()}
        result = subprocess.run(
            [COMPILER, "run", self.ir, "--engine", self.engine, "--grant", f"source={src}",
             "--grant", f"dest={dest}", "--grant", "input", "--grant", "out"],
            input=(command + "\n").encode(), stdout=subprocess.PIPE, check=True, timeout=55)
        assert before == {p: p.read_bytes() for p in src.rglob("*") if p.is_file()}
        if publish:
            assert list(dest.iterdir()) == [dest / IMAGE], (command[:90], result.stdout[:120])
        else:
            assert prior == {p: p.read_bytes() for p in dest.iterdir()}
        assert result.stdout == expected, (command[:90], result.stdout[:150], expected[:150])
        self.results += 1
        return dest

    def pack(self, tree):
        src = self.folder()
        for name, data in tree.items():
            if data is None:
                (src / name).mkdir()
            else:
                (src / name).write_bytes(data)
        model = Model(tree)
        dest = self.invoke(src, "pack", b"ok 1\n", True)
        Wire((dest / IMAGE).read_bytes(), model)
        return dest, model

    def stage1(self):
        tree = {"a": b"", "dir": None, "dir/b": bytes(range(255)),
                "dir/c": bytes(range(256)), "dir/empty": None,
                "z": bytes(range(256)) + b"\xff"}
        src, model = self.pack(tree)
        self.invoke(src, "check", b"ok 1\n")
        self.invoke(src, "list",
                    b"f a 1 0 1\nd dir\nf dir/b 2 255 1\nf dir/c 3 256 1\nd dir/empty\nf z 4 257 1\n")
        for name, data in tree.items():
            if data is not None:
                self.invoke(src, f"get {name}", data)
        self.invoke(src, "extents z", b"0 2 256\n256 3 1\n")
        self.invoke(src, "get z 255 2", b"\xff\xff")
        self.invoke(src, "get z 256 2", b"error range 256 0\n")
        self.invoke(src, "get dir", b"error directory 2 0\n")
        self.completed = 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    parser.add_argument("--through", type=int, choices=range(1, 2), required=True)
    args = parser.parse_args()
    TARGET.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=TARGET) as work:
        suite = Suite(args.engine, Path(work))
        try:
            for n in range(1, args.through + 1):
                getattr(suite, f"stage{n}")()
        except Exception as exc:
            print(f"{args.engine} expected={args.through} completed={suite.completed} "
                  f"results={suite.results} failed {exc}")
            raise
        print(f"{args.engine} expected={args.through} completed={suite.completed} "
              f"results={suite.results} complete")


if __name__ == "__main__":
    main()
