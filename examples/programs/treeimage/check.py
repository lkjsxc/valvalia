"""Independent Tree Image model, wire reader and two-engine checks."""
import argparse
from collections import Counter
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, field
import hashlib
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile

if not __debug__:
    raise RuntimeError("The wire oracle requires Python assertions")

HERE = Path(__file__).parent
TARGET = Path("target/treeimage")
IMAGE = "tree.img"
BLOCK = 256
HOLE = 65535
COMPILER = os.environ["VALVALIA_COMPILER"]
SCALE = int(os.environ.get("VALVALIA_TREEIMAGE_TIMEOUT_SCALE", "1"))
if SCALE < 1:
    raise ValueError("VALVALIA_TREEIMAGE_TIMEOUT_SCALE must be a positive integer")
COMMAND_SECONDS = 90 * SCALE
WRITER_SECONDS = 120 * SCALE


def digest(data):
    h = 2166136261
    for byte in data:
        h = (h ^ byte) * 16777619 & 0xffffffff
    return h


def checked_ir(source):
    # Only reuse this compiler's output for the same complete source tree.
    h = hashlib.sha256(Path(COMPILER).read_bytes())
    h.update(str(source.resolve()).encode() + b"\0")
    for path in sorted(source.parent.glob("*.vva")):
        h.update(str(path.resolve()).encode() + b"\0")
        h.update(hashlib.sha256(path.read_bytes()).digest())
    ir = TARGET / (h.hexdigest() + ".vvair")
    if not ir.exists():
        with tempfile.TemporaryDirectory(dir=TARGET) as work:
            tmp = Path(work) / "app.vvair"
            subprocess.run([COMPILER, "ir", source, "-o", tmp], check=True, timeout=COMMAND_SECONDS)
            tmp.replace(ir)
    return ir


@dataclass
class Root:
    generation: int = 1
    paths: dict = field(default_factory=dict)
    data: dict = field(default_factory=dict)
    pages: dict = field(default_factory=dict)


class Model:
    def __init__(self, tree, version=1):
        self.version = version
        self.capacity = {1: 128, 2: 320, 3: 384}[version]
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
        return next(i for i in range(self.capacity) if i not in used)


    def touch(self, inode, index):
        pages = self.live.pages[inode]
        old = pages[index]
        if old == HOLE or self.owners()[old] > 1:
            pages[index] = self.free()

    def edit(self, lines):
        self.generation += 1
        self.live.generation = self.generation
        for line in lines:
            op, path, *args = line.split()
            root = self.live
            inode = root.paths.get(path)
            if op == "snapshot":
                self.roots[path] = deepcopy(root)
            elif op == "drop":
                del self.roots[path]
            elif op == "restore":
                self.roots["live"] = deepcopy(self.roots[path])
                self.live.generation = self.generation
            elif op == "refs":
                assert self.owners()[int(path)] == int(args[0])
            elif op == "mkdir":
                root.paths[path] = 0
            elif op == "create":
                self.new(path)
            elif op == "link":
                root.paths[args[0]] = inode
            elif op == "rename":
                for name in list(root.paths):
                    if name == path or name.startswith(path + "/"):
                        root.paths[args[0] + name[len(path):]] = root.paths.pop(name)
            elif op == "unlink":
                del root.paths[path]
                if inode and inode not in root.paths.values():
                    del root.data[inode], root.pages[inode]
            elif op in ("write", "expect"):
                at, chunk = int(args[0]), bytes.fromhex(args[1])
                old = root.data[inode]
                end = at + len(chunk)
                if op == "expect":
                    assert old[at:end] == chunk
                    continue
                root.data[inode] = old[:at].ljust(at, b"\0") + chunk + old[end:]
                pages = root.pages[inode]
                pages.extend([HOLE] * ((end + 255) // 256 - len(pages)))
                for index in range(at // 256, (end + 255) // 256):
                    self.touch(inode, index)
            elif op == "truncate":
                n = int(args[0])
                data = root.data[inode]
                root.data[inode] = data[:n].ljust(n, b"\0")
                pages = root.pages[inode]
                size = (n + 255) // 256
                del pages[size:]
                pages.extend([HOLE] * (size - len(pages)))
                if n < len(data) and n % 256 and pages[-1] != HOLE:
                    self.touch(inode, size - 1)
            else:
                raise ValueError(line)


class Wire:
    def __init__(self, raw, model):
        self.raw = raw
        self.at = 0
        self.entries = {}
        self.inodes = {}
        magic, version, gen, size, roots, next_id, meta, data = struct.unpack_from("<4s7I", raw)
        self.base = size + 32
        assert (magic, version, gen, roots, next_id) == (
            b"TREE", model.version, model.generation, len(model.roots), model.next_id)
        assert len(raw) == self.base + 256 * model.capacity
        assert digest(raw[:24] + bytes(4) + raw[28:self.base]) == meta
        assert digest(raw[self.base:]) == data
        self.at = 32
        if version == 3:
            assert self.word() == int.from_bytes(b"MAP3", "little")
        if version >= 2:
            assert self.word() == model.capacity
        end = self.at + model.capacity // 8
        assert int.from_bytes(raw[self.at:end], "little") == sum(1 << n for n in model.owners())
        self.at = end
        pool = bytearray(256 * model.capacity)
        identity = {}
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
                if version == 1:
                    slots = [HOLE if b == 255 else b for b in raw[self.at:self.at+n]]
                else:
                    slots = list(struct.unpack_from(f"<{n}H", raw, self.at))
                self.at += n * min(version, 2)
                if version == 3:
                    unused = (-2*n) % BLOCK
                    assert raw[self.at:self.at+unused] == b"\xff" * unused
                    self.at += unused
                assert slots == root.pages[inode], (slots, root.pages[inode])
                for j, slot in enumerate(slots):
                    chunk = root.data[inode][256*j:256*j+256].ljust(256, b"\0")
                    if slot == HOLE:
                        assert chunk == bytes(256)
                    else:
                        assert 0 <= slot < model.capacity
                        assert identity.setdefault(slot, (inode, j)) == (inode, j)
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
        self.executables = {}
        self.width = 2

    def folder(self):
        return Path(tempfile.mkdtemp(dir=self.work))

    def command(self, src, dest):
        if self.engine == "native":
            key = self.ir, self.width
            if key not in self.executables:
                executable = self.work / (self.ir.stem + str(self.width) + ".elf")
                subprocess.run([COMPILER, "build", self.ir, "-o", executable,
                                "--grant", "source=env:TREE_SOURCE", "--grant", "dest=env:TREE_DEST",
                                "--grant", "input", "--grant", "out", "--grant", f"workers={self.width}"], check=True, timeout=COMMAND_SECONDS)
                self.executables[key] = executable
            argv = [self.executables[key]]
        else:
            argv = [COMPILER, "run", self.ir, "--engine", self.engine, "--grant", f"source={src}",
                    "--grant", f"dest={dest}", "--grant", "input", "--grant", "out", "--grant", f"workers={self.width}"]
        return argv

    def invoke(self, src, command, expected, publish=False, dest=None):
        dest = dest or self.folder()
        before = {p: p.read_bytes() for p in src.rglob("*") if p.is_file()}
        prior = {p: p.read_bytes() for p in dest.iterdir()}
        argv = self.command(src, dest)
        result = subprocess.run(
            argv, env=dict(os.environ, TREE_SOURCE=str(src), TREE_DEST=str(dest)),
            input=(command + "\n").encode(), stdout=subprocess.PIPE, check=True, timeout=COMMAND_SECONDS)
        assert before == {p: p.read_bytes() for p in src.rglob("*") if p.is_file()}
        if publish:
            assert list(dest.iterdir()) == [dest / IMAGE], (command[:90], result.stdout[:120])
        else:
            assert prior == {p: p.read_bytes() for p in dest.iterdir()}
        if expected is None:
            return result.stdout
        assert result.stdout == expected, (command[:90], result.stdout[:150], expected[:150])
        self.results += 1
        return dest

    def pack(self, tree, version=1):
        src = self.folder()
        for name, data in tree.items():
            if data is None:
                (src / name).mkdir()
            else:
                (src / name).write_bytes(data)
        model = Model(tree, version)
        dest = self.invoke(src, "pack" if version == 1 else f"pack{version}", b"ok 1\n", True)
        Wire((dest / IMAGE).read_bytes(), model)
        return dest, model

    def batch(self, src, queries):
        request = "batch\n" + "\n".join(query for query, _ in queries)
        answer = b"DATA" + b"".join(struct.pack("<I", len(data)) + data for _, data in queries)
        self.invoke(src, request, answer)
        self.results += len(queries) - 1

    def stage1(self, sample=False):
        tree = {"a": b"", "dir": None, "dir/b": bytes(range(255)),
                "dir/c": bytes(range(256)), "dir/empty": None,
                "z": bytes(range(256)) + b"\xff"}
        src, model = self.pack(tree)
        if sample:
            observed = {"1.pack"}
            self.batch(src, [("get z 255 2", b"\xff\xff")])
            observed.add("1.get-z-255-2")
            self.invoke(src, "get z 256 2", b"error range 256 0\n")
            observed.add("1.range-256")
            return observed
        listing = b"f a 1 0 1\nd dir\nf dir/b 2 255 1\nf dir/c 3 256 1\nd dir/empty\nf z 4 257 1\n"
        queries = [("check", b"ok 1\n"), ("list", listing)]
        queries.extend((f"get {name}", data) for name, data in tree.items() if data is not None)
        queries.extend([("extents z", b"0 2 256\n256 3 1\n"), ("get z 255 2", b"\xff\xff")])
        self.batch(src, queries)
        self.invoke(src, "get z 256 2", b"error range 256 0\n")
        self.invoke(src, "get dir", b"error directory 2 0\n")
        self.invoke(src, "batch\nget a\nget absent", b"error missing 1 3\n")
        bounded, _ = self.pack({"a": None, "a/b": None, "a/b/c": None,
                                "a/b/c/d": b"\0" * 4097})
        self.invoke(bounded, "get a/b/c/d", bytes(4097))
        self.completed = 1


    def edit(self, src, model, *lines):
        newer = deepcopy(model)
        newer.edit(lines)
        dest = self.invoke(src, "edit\n" + "\n".join(lines),
                           f"ok {newer.generation}\n".encode(), True)
        Wire((src / IMAGE).read_bytes(), model)
        Wire((dest / IMAGE).read_bytes(), newer)
        return dest, newer

    def stage2(self):
        base, old = self.pack({"a": b"a" * 512, "d": None, "d/child": None})
        mixed = bytes(257) + b"\xfe"
        changed, model = self.edit(
            base, old, "mkdir other", "link a d/b", "write d/b 255 0042",
            "expect a 254 610042", "truncate a 257", "truncate d/b 512",
            "expect a 256 420000", "rename d/b other/b", "create d/c",
            "write d/c 512 ff", "rename d/child other/child", "unlink d/c")
        self.invoke(changed, "get other/b", model.live.data[1])
        newer, current = self.edit(
            changed, model, "truncate a 256", "write other/b 512 fe",
            "expect a 255 " + mixed.hex(), "unlink a")
        self.invoke(newer, "get other/b", current.live.data[1])
        self.invoke(newer, "extents other/b", b"0 0 256\n256 255 256\n512 1 1\n")
        self.invoke(base, "edit\nwrite a 0 ff\nunlink missing", b"error missing 1 3\n")
        self.invoke(base, "edit\nlink d x", b"error directory 2 2\n")
        self.invoke(base, "edit\nrename d d/child/new", b"error cycle 2 2\n")
        full, _ = self.pack({"a": b"z" * 32768})
        self.invoke(full, "edit\ncreate b\nwrite b 0 00", b"error space 128 3\n")
        occupied = self.folder()
        (occupied / IMAGE).write_bytes(b"held")
        self.invoke(base, "edit\nunlink a", b"error occupied 0 0\n", dest=occupied)
        self.invoke(base, "edit\nmkdir d/child/j\nmkdir d/child/j/k\nmkdir d/child/j/k/l",
                    b"error path 5 4\n")
        self.completed = 2


    def reference_case(self, src, model):
        # This oracle and input stay identical when the program is changed.
        count = model.owners()[0]
        assert count == 2
        self.invoke(src, "owners 0", f"0 {count} live:1:0 s:1:0\n".encode())

    def wrong_version(self, src, model):
        original = self.ir
        scratch = self.folder()
        for path in HERE.glob("*.vva"):
            shutil.copyfile(path, scratch / path.name)
        report = scratch / "report.vva"
        source = report.read_text()
        assert source.count("row.count += 1;") == 1
        report.write_text(source.replace("row.count += 1;", "row.count += file.links;"))
        self.ir = checked_ir(scratch / "main.vva")
        try:
            self.reference_case(src, model)
        except AssertionError as mismatch:
            actual = mismatch.args[0]
            assert actual == ("owners 0", b"0 3 live:1:0 s:1:0\n", b"0 2 live:1:0 s:1:0\n")
            print(self.engine, "wrong version rejected", actual, flush=True)
            self.results += 1
        else:
            raise AssertionError("owner mutant survived")
        finally:
            self.ir = original

    def brand(self):
        src = HERE / "fixtures/brand.vva"
        subprocess.run([COMPILER, "run", checked_ir(src), "--engine", self.engine],
                       check=True, timeout=COMMAND_SECONDS)
        self.results += 1
        wrong = self.work / "foreign.vva"
        wrong.write_text(src.read_text().replace(
            "finish(&mut packet, length)", "finish(&mut other, length)"))
        result = subprocess.run([COMPILER, "check", wrong], capture_output=True, timeout=COMMAND_SECONDS)
        report = result.stderr + result.stdout
        assert result.returncode != 0 and b":11:5: E_BRAND foreign arena handle" in report, report
        print(self.engine, report.splitlines()[0].decode(), flush=True)
        self.results += 1

    def stage3(self):
        self.brand()
        base, original = self.pack({"a": b"\x01"})
        script = (HERE / "fixtures/owners.txt").read_text().splitlines()
        assert script[0] == "edit"
        shared, model = self.edit(base, original, *script[1:])
        self.reference_case(shared, model)
        self.wrong_version(shared, model)
        self.invoke(shared, "roots", b"live 2 1 1\ns 2 2 1\n")
        changed, cow = self.edit(shared, model, "refs 0 2", "write a 0 02", "refs 0 1")
        self.batch(changed, [("at s get b", b"\x01"), ("get a", b"\x02")])
        deleted, invisible = self.edit(changed, cow, "unlink a", "refs 0 1", "refs 1 0")
        restored, back = self.edit(deleted, invisible, "restore s", "refs 0 2")
        self.invoke(restored, "get b", b"\x01")
        self.edit(restored, back, "drop s", "refs 0 1", "unlink a", "unlink b", "refs 0 0")
        self.invoke(shared, "edit\nsnapshot t\nsnapshot u\nsnapshot v",
                    b"error snapshot-limit 3 4\n")
        full, initial = self.pack({"a": b"z" * 32768})
        pinned, state = self.edit(full, initial, "snapshot hold")
        self.invoke(pinned, "edit\nwrite a 0 ff", b"error space 128 2\n")
        self.edit(pinned, state, "drop hold", "write a 0 ff")
        self.edit(shared, model, "truncate a 0", "refs 0 1", "restore s",
                  "write b 1 0304", "truncate a 2", "snapshot t",
                  "truncate b 1", "truncate a 3", "expect b 0 010000")
        self.completed = 3


    def damage(self, wire, offset, replacement, reseal=True):
        raw = bytearray(wire.raw)
        if isinstance(replacement, int):
            replacement = struct.pack("<I", replacement)
        raw[offset:offset + len(replacement)] = replacement
        if reseal:
            struct.pack_into("<I", raw, 28, digest(raw[wire.base:]))
            raw[24:28] = bytes(4)
            struct.pack_into("<I", raw, 24, digest(raw[:wire.base]))
        assert raw != wire.raw
        folder = self.folder()
        (folder / IMAGE).write_bytes(raw)
        return folder

    def extracts(self, src, model):
        queries = []
        for label, root in model.roots.items():
            for path, inode in root.paths.items():
                if inode:
                    queries.append((f"at {label} get {path}", root.data[inode]))
        self.batch(src, queries)

    def stage4(self):
        packed, first = self.pack({"a": bytes(range(256)) + b"!", "b": b"z",
                                   "d": None, "d/e": None})
        src, model = self.edit(packed, first, "link a d/f", "snapshot s")
        wire = Wire((src / IMAGE).read_bytes(), model)
        a = wire.inodes["live", 1]
        b = wire.inodes["live", 2]
        saved = wire.inodes["s", 1]
        entry = wire.entries["live", "b"]
        directory = wire.entries["live", "d"]
        summary = b"scan 2 2 10 4 6 3\n"
        self.invoke(src, "scan", summary)
        self.invoke(src, "repair", b"error clean 0 0\n")
        self.extracts(src, model)
        # Input and recovered generations must match the healthy image byte for byte.
        for offset, value, code, seal in [
                (32, b"\x06", "missing-bit", False),
                (47, b"\x80", "extra-bit", True),
                (saved + 8, 99, "links", True)]:
            broken = self.damage(wire, offset, value, seal)
            self.invoke(broken, "scan", f"error {code} {offset} 0\n".encode())
            repaired = self.invoke(broken, "repair", b"repaired 1\n", True)
            assert (repaired / IMAGE).read_bytes() == wire.raw
            Wire((repaired / IMAGE).read_bytes(), model)
            self.invoke(repaired, "scan", summary)
            self.extracts(repaired, model)
        updated, after = self.edit(repaired, model, "write d/f 256 7f", "refs 1 1")
        self.extracts(updated, after)
        # Change one fact at a time. Recalculate both enclosing checks unless
        # the checksum itself is the subject of the test.
        corruptions = [
            (4, 3, "version", 4, True),
            (a + 4, 256, "length", a + 4, True),
            (a + 16, b"\x80", "pointer", a + 16, True),
            (b + 16, b"\x00", "alias", b + 16, True),
            (saved + 16, b"\x02", "alias", saved + 16, True),
            (b, 1, "duplicate-inode", b, True),
            (entry + 12, b"a", "duplicate", entry, True),
            (directory, 4, "cycle", directory, True),
            (entry, 1, "parent-file", entry, True),
            (wire.base + 257, b"x", "tail", wire.base + 257, True),
            (wire.base + 768, b"x", "orphan-data", wire.base + 768, True),
            (wire.base, b"x", "payload", 28, False),
            (24, 0, "metadata", 24, False),
        ]
        for offset, value, code, where, seal in corruptions:
            broken = self.damage(wire, offset, value, seal)
            self.invoke(broken, "repair", f"error {code} {where} 0\n".encode())
        # A bad bitmap cannot explain unrelated stale header damage.
        mixed = self.damage(wire, 32, b"\x06", False)
        stale = bytearray((mixed / IMAGE).read_bytes())
        stale[20] += 1
        (mixed / IMAGE).write_bytes(stale)
        self.invoke(mixed, "repair", b"error metadata 24 0\n")
        small, clean = self.pack({"a": b"x"})
        raw = Wire((small / IMAGE).read_bytes(), clean)
        bad = self.damage(raw, 32, b"\0", False)
        self.invoke(bad, "scan detail",
                    b"scan 1 1 1 1 1 1\nroot 48 live 1 1 1\nentry 68 1 0 1 1 a\n"
                    b"inode 81 1 1 1 1 68\npage 97 0 0 98 1\nslot 98 0 1 0 1\n"
                    b"fix 32 missing-bit 0 1\n")
        self.completed = 4


    def verify_roots(self, src, model):
        Wire((src / IMAGE).read_bytes(), model)
        self.extracts(src, model)
        rows = [[] for _ in range(model.capacity)]
        for label, root in model.roots.items():
            for inode, pages in root.pages.items():
                for index, slot in enumerate(pages):
                    if slot != HOLE:
                        rows[slot].append(f" {label}:{inode}:{index}")
        expected = "".join(f"{i} {len(row)}{''.join(row)}\n" for i, row in enumerate(rows))
        self.invoke(src, "owners", expected.encode())

    def stage5(self):
        base, initial = self.pack({"a": b"a", "d": None})
        old, model = self.edit(base, initial, "link a d/b", "truncate a 32768", "snapshot old")
        self.invoke(old, "edit\ntruncate a 32769", b"error range 32769 2\n")
        wide = self.invoke(old, "upgrade", b"ok 2\n", True)
        model.version, model.capacity = 2, 320
        self.verify_roots(wide, model)
        self.invoke(wide, "upgrade", b"error version 4 0\n")
        changed, after = self.edit(wide, model, "write d/b 32768 fe", "write a 81919 7f")
        self.verify_roots(changed, after)
        self.invoke(changed, "edit\nwrite a 81920 00", b"error range 81920 2\n")
        self.invoke(changed, "edit\ntruncate a 81921", b"error range 81921 2\n")
        self.invoke(changed, "scan", b"scan 3 2 6 2 4 3\n")
        full, total = self.pack({"x": bytes(81919) + b"A"}, 2)
        self.invoke(full, "edit\ncreate y\nwrite y 0 ff", b"error space 320 3\n")
        self.invoke(full, "get x 81919 1", b"A")
        wire = Wire((full / IMAGE).read_bytes(), total)
        pos = wire.inodes["live", 1] + 16
        for offset, value, code in [(pos + 2, b"\0\0", "alias"),
                                    (pos + 638, struct.pack("<H", 320), "pointer"),
                                    (32, 328, "pool"), (32, 319, "pool")]:
            bad = self.damage(wire, offset, value)
            self.invoke(bad, "repair", f"error {code} {offset} 0\n".encode())
            self.invoke(bad, "check", f"error {code} {offset} 0\n".encode())
        bad = self.damage(wire, 75, b"\x7f", False)
        repaired = self.invoke(bad, "repair", b"repaired 1\n", True)
        assert (repaired / IMAGE).read_bytes() == wire.raw
        # Remove one map byte, preserving a full pool and both checksums.
        broken = self.folder()
        raw = bytearray(wire.raw)
        del raw[wire.base-1]
        struct.pack_into("<I", raw, 12, wire.base - 33)
        raw[24:28] = bytes(4)
        struct.pack_into("<I", raw, 24, digest(raw[:wire.base-1]))
        (broken / IMAGE).write_bytes(raw)
        for op in ("check", "repair"):
            self.invoke(broken, op, f"error short-field {pos} 0\n".encode())
        self.completed = 5


    def stage6(self):
        generic = HERE / "fixtures/borrow.vva"
        assert checked_ir(generic) != checked_ir(HERE / "fixtures/brand.vva")
        local = self.folder() / "local.vva"
        local.write_text(generic.read_text().replace(
            "let mut it = lookup(s);", "let mut it = Pages { store:s, done:false };"))
        assert generic.read_bytes() != local.read_bytes()
        for case in (generic, local):
            subprocess.run([COMPILER, "run", checked_ir(case), "--engine", self.engine],
                           check=True, timeout=COMMAND_SECONDS)
            self.results += 1
        payload = b"A" * 65280 + b"Z" * 256
        base, initial = self.pack({"a": payload}, 2)
        src, model = self.edit(base, initial, "truncate a 66048", "write a 66047 ff",
                               "create b", "write b 0 " + b"error missing 1 3\n".hex())
        wire = Wire((src / IMAGE).read_bytes(), model)
        start = wire.inodes["live", 1] + 16
        assert struct.unpack_from("<257H", wire.raw, start) == (*range(256), HOLE)
        data = model.live.data[1]
        near = [("get a 65024 1", b"A"), ("get a 65536 1", b"\0")]
        probes = near + [("get a 65280 1", b"Z")]
        self.batch(src, probes)
        scratch = self.folder()
        for path in HERE.glob("*.vva"):
            shutil.copyfile(path, scratch / path.name)
        reader = scratch / "batch.vva"
        source = reader.read_text()
        assert source.count("if slot != HOLE {") == 1
        reader.write_text(source.replace("if slot != HOLE {", "if slot != HOLE && slot != 255 {"))
        original = self.ir
        self.ir = checked_ir(scratch / "main.vva")
        try:
            self.batch(src, probes)
        except AssertionError as mismatch:
            command, actual, expected = mismatch.args[0]
            assert command == "batch\n" + "\n".join(q for q, _ in probes)
            assert actual == expected[:-1] + b"\0" and expected[-1:] == b"Z"
            print(self.engine, "slot 255 mismatch 00 vs 5a, controls 41 and 00", flush=True)
            self.results += len(probes)
        else:
            raise AssertionError("range mutant survived")
        finally:
            self.ir = original
        requests = [(f"get a {a} {b-a}", data[a:b]) for a, b in [
            (66048, 66048), (65533, 66048), (254, 65541), (0, 1), (257, 257)]]
        requests += [("get b", b"error missing 1 3\n")]
        expected = [d for q, d in requests] + [f"read {len(wire.raw)} peak 1\n".encode()]
        self.invoke(src, "batch stats 71\n" + "\n".join(q for q, d in requests),
                    b"DATA" + b"".join(struct.pack("<I", len(d)) + d for d in expected))
        self.invoke(src, "batch\nget b\nget a 66048 1", b"error range 66048 3\n")
        self.invoke(src, "batch\nget a 66049 0", b"error range 66049 2\n")
        last = 262144 - 20 - 3 * len(data)
        self.batch(src, [("get a", data)] * 3 + [(f"get a 0 {last}", data[:last])])
        self.invoke(src, "batch\n" + "get a\n" * 3 + f"get a 0 {last+1}",
                    b"error reply-limit 262144 5\n")
        for raw, message in [(wire.raw[:-1], f"short-image {len(wire.raw)-1}"),
                             (wire.raw + b"!", f"trailing {len(wire.raw)}")]:
            bad = self.folder()
            (bad / IMAGE).write_bytes(raw)
            self.invoke(bad, "batch\nget a 0 1", f"error {message} 0\n".encode())
        for offset, seal, message in [(wire.base + 65280, False, "payload 28"),
                                      (wire.base + 319*256, True, "orphan-data 319"),
                                      (wire.base + 257*256 + 255, True, "tail 257")]:
            bad = self.damage(wire, offset, b"!", seal)
            self.invoke(bad, "batch\nget a 0 1", f"error {message} 0\n".encode())
        self.completed = 6


    def stage7(self):
        import io
        import tarfile

        def write(entries):
            output = io.BytesIO()
            with tarfile.open(fileobj=output, mode="w", format=tarfile.USTAR_FORMAT) as archive:
                for path, body in entries:
                    info = tarfile.TarInfo(path)
                    if isinstance(body, bytes):
                        info.size = len(body)
                        archive.addfile(info, io.BytesIO(body))
                    else:
                        if body is None:
                            info.type = tarfile.DIRTYPE
                        else:
                            info.type = tarfile.LNKTYPE
                            info.linkname = body
                        archive.addfile(info)
            return output.getvalue()

        def read(blob, root):
            assert len(blob) % 512 == 0 and blob[-1024:] == bytes(1024)
            with tarfile.open(fileobj=io.BytesIO(blob), mode="r:", format=tarfile.USTAR_FORMAT) as tar:
                groups = {}
                seen = set()
                for info in tar:
                    name = info.name
                    assert name not in seen
                    seen.add(name)
                    inode = root.paths[name]
                    if not inode:
                        assert info.isdir()
                        continue
                    if inode in groups:
                        assert info.islnk() and info.linkname == groups[inode]
                    else:
                        assert info.isfile()
                        groups[inode] = name
                    assert tar.extractfile(info).read() == root.data[inode]
                assert seen == set(root.paths)
                self.results += len(seen)

        def submit(data, expected, publish=False):
            source = self.folder()
            (source / "tree.tar").write_bytes(data)
            return self.invoke(source, "untar", expected, publish)

        items = [("d", None), ("d/empty", None), ("d/x", bytes(range(256)) * 2 + b"\0"),
                 ("a", "d/x"), ("b", "a"), ("zero", b""), ("z", b"!")]
        blob = write(items)
        folder = submit(blob, b"ok 1\n", True)
        model = Model({k: v for k, v in items if not isinstance(v, str)}, 2)
        model.live.paths.update(a=1, b=1)
        self.verify_roots(folder, model)
        changed, newer = self.edit(folder, model, "snapshot export", "write a 2048 ff",
                                   "unlink b", "mkdir e", "rename d e/d")
        for label, root in newer.roots.items():
            read(self.invoke(changed, "tar " + label, None), root)
        self.invoke(changed, "tar absent", b"error unknown-root 0 0\n")

        def change(offset, data, reseal=True):
            altered = bytearray(blob)
            altered[offset:offset + len(data)] = data
            base = offset // 512 * 512
            if reseal:
                altered[base+148:base+156] = b" " * 8
                total = sum(altered[base:base+512])
                altered[base+148:base+156] = f"{total:06o}\0 ".encode()
            return altered

        last = 8 * 512
        assert blob[last:last+2] == b"z\0"
        for bad, reason in [
                (write([("x", b""), ("x", b"")]), "exists 1"),
                (write([("../a", b"")]), "path 1"),
                (write([("/abs", b"")]), "path 1"),
                (write([("a", "z"), ("z", b"x")]), "missing 1"),
                (write([("x", None), ("z", "x")]), "directory 1"),
                (write([(str(i), b"") for i in range(33)]), "files 32"),
                (change(last, b"y", False), f"tar-checksum {last+148}"),
                (change(last+156, b"2"), f"tar-type {last+156}"),
                (change(last+124, b"8"), f"tar-number {last+124}"),
                (change(last+124, b"77777777777"), f"tar-size {last+124}"),
                (change(last+257, b"U"), f"tar-format {last+257}"),
                (change(last+513, b"x", False), f"tar-padding {last+513}"),
                (blob[:last+513], f"tar-short {last+512}"),
                (blob[:last+1536], f"tar-end {last+1024}"),
                (blob[:-1] + b"!", f"tar-padding {len(blob)-1}")]:
            submit(bad, f"error {reason} 0\n".encode())
        self.completed = 7


    def process(self, src, dest):
        argv = self.command(src, dest)
        return subprocess.Popen(argv, env=dict(os.environ, TREE_SOURCE=str(src), TREE_DEST=str(dest)),
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, start_new_session=True)

    @contextmanager
    def writer(self, src, dest):
        with self.process(src, dest) as p:
            try:
                yield p
            finally:
                if p.poll() is None:
                    p.kill()
                    p.wait(timeout=10)

    def pause_ir(self, module, boundaries):
        scratch = self.folder()
        for path in HERE.glob("*.vva"):
            shutil.copyfile(path, scratch / path.name)
        target = scratch / (module + ".vva")
        source = target.read_text()
        for index, statement in enumerate(boundaries):
            assert source.count(statement) == 1
            # A private gate file tells the fixture which boundary to hold.
            source = source.replace(statement, f'pause(dest, "gate{index}");\n    ' + statement)
        # Inject one directory sync error after the real rename. Keep
        # the production conversion from errno and the published image.
        if module == "update":
            assert source.count('io(dest.sync(), "uncertain")') == 1
            source = source.replace('io(dest.sync(), "uncertain")', 'io(maybe_sync(dest), "uncertain")')
            source += """
fn maybe_sync(dest: &mut Directory) -> Result<(), i64> {
    if let Ok(_) = dest.open_regular("fail-sync") {
        return Err(5);
    }
    dest.sync()
}
"""
        target.write_text(source + """
fn pause(dest: &mut Directory, name: &str) {
    if let Ok(mut gate) = dest.open_regular(name) {
        let mark = dest.create_private("reached").unwrap();
        drop(mark);
        gate.lock_wait().unwrap();
    }
}
""")
        return checked_ir(scratch / "main.vva")

    def interrupt(self, src, dest, op, index):
        import fcntl
        import signal
        import time
        gate = dest / f"gate{index}"
        marker = dest / "reached"
        with gate.open("wb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            p = self.process(src, dest)
            try:
                p.stdin.write((op + "\n").encode())
                p.stdin.close()
                deadline = time.monotonic() + WRITER_SECONDS
                while not marker.exists():
                    assert time.monotonic() < deadline, ("missing boundary", index)
                    if p.poll() is not None:
                        raise AssertionError((index, p.returncode, p.stdout.read()))
                    time.sleep(.02)
            finally:
                if p.poll() is None:
                    os.killpg(p.pid, signal.SIGKILL)
                p.wait(timeout=10)
            assert p.returncode == -signal.SIGKILL and p.stdout.read() == b""
            p.stdout.close()
        marker.unlink()
        gate.unlink()
        self.results += 1

    def decision(self):
        source = HERE / "fixtures/decision.vva"
        assert checked_ir(source) != checked_ir(HERE / "fixtures/borrow.vva")
        subprocess.run([COMPILER, "run", checked_ir(source), "--engine", self.engine],
                       check=True, timeout=COMMAND_SECONDS)
        self.results += 1
        wrong = self.work / "abandon.vva"
        wrong.write_text(source.read_text().replace("        p.cancel();", "        // abandoned"))
        result = subprocess.run([COMPILER, "check", wrong], capture_output=True, timeout=COMMAND_SECONDS)
        report = result.stderr + result.stdout
        assert result.returncode and b":10:9: E_OBLIGATION cannot drop p" in report, report
        print(self.engine, report.splitlines()[0].decode(), flush=True)
        self.results += 1

    def stage8(self):
        self.decision()
        src, old = self.pack({"a": b"x"})
        op = "update 1\nwrite a 0 41"
        new = deepcopy(old)
        new.edit(["write a 0 41"])

        def clone():
            folder = self.folder()
            shutil.copyfile(src / IMAGE, folder / IMAGE)
            return folder

        def update(folder, request, expected):
            with self.writer(src, folder) as p:
                actual, _ = p.communicate((request + "\n").encode(), timeout=WRITER_SECONDS)
                assert p.returncode == 0 and actual == expected, actual
                self.results += 1

        folder = clone()
        update(folder, op, b"ok 2\n")
        self.verify_roots(folder, new)
        lock_id = (folder / "tree.lock").stat().st_ino
        update(folder, op, b"error stale 2 0\n")
        assert (folder / "tree.lock").stat().st_ino == lock_id
        (folder / "tree.next").write_bytes(b"interrupted")
        update(folder, "update 2\nunlink absent", b"error missing 1 2\n")
        assert (folder / "tree.next").read_bytes() == b"interrupted"
        update(folder, "update 2\nwrite a 0 42", b"ok 3\n")
        assert not (folder / "tree.next").exists()

        boundaries = ['let mut file = io(dest.create_private(NEXT)',
                      'io(file.write_all(bytes)', 'let staged = load(dest, NEXT)',
                      'io(file.sync()', 'io(dest.rename(NEXT, IMAGE)', 'io(dest.sync(), "uncertain")',
                      'Ok(format!("ok {}']
        original = self.ir
        instrumented = self.pause_ir("update", boundaries)
        for i in range(len(boundaries)):
            folder = clone()
            self.ir = instrumented
            try:
                self.interrupt(src, folder, op, i)
            finally:
                self.ir = original
            model = old if i < 5 else new
            Wire((folder / IMAGE).read_bytes(), model)
            self.invoke(folder, "check", f"ok {model.generation}\n".encode())
            assert (folder / "tree.next").exists() == (1 <= i < 5)
            if i < 5:
                update(folder, op, b"ok 2\n")
                Wire((folder / IMAGE).read_bytes(), new)

        folder = clone()
        (folder / "fail-sync").touch()
        self.ir = instrumented
        try:
            update(folder, op, b"error uncertain 5 0\n")
        finally:
            self.ir = original
        Wire((folder / IMAGE).read_bytes(), new)
        update(folder, op, b"error stale 2 0\n")

        folder = clone()
        with self.writer(src, folder) as a, self.writer(src, folder) as b:
            for proc, byte in [(a, "41"), (b, "42")]:
                proc.stdin.write(f"update 1\nwrite a 0 {byte}\n".encode())
                proc.stdin.close()
            for proc in (a, b):
                assert proc.wait(timeout=WRITER_SECONDS) == 0
            replies = [a.stdout.read(), b.stdout.read()]
            assert sorted(replies) == [b"error stale 2 0\n", b"ok 2\n"]
        winner = replies.index(b"ok 2\n")
        new.live.data[1] = [b"A", b"B"][winner]
        self.verify_roots(folder, new)
        self.results += 2
        self.completed = 8


    def compact(self, src, model, capacity, labels):
        target = deepcopy(model)
        target.version, target.capacity = max(model.version, 2), capacity
        target.generation += 1
        target.live.generation = target.generation
        target.roots = {label: target.roots[label] for label in ["live", *labels]}
        moved = {p: i for i, p in enumerate(sorted(target.owners()))}
        for root in target.roots.values():
            for inode, pages in root.pages.items():
                root.pages[inode] = [moved[p] if p != HOLE else HOLE for p in pages]
        command = " ".join(["compact", str(capacity), *labels])
        dest = self.invoke(src, command, f"ok {target.generation}\n".encode(), True)
        self.verify_roots(dest, target)
        return dest, target

    def stage9(self):
        base, model = self.pack({"a": b"x", "b": b"x", "c": b"c" * 512, "d": b"d"})
        shared, old = self.edit(base, model, "snapshot omit", "unlink c", "link a alias",
                                "truncate b 655", "snapshot keep", "write d 0 ff")
        self.verify_roots(shared, old)
        self.invoke(shared, "compact 7", b"error capacity 7 0\n")
        self.invoke(shared, "compact 8 keep keep", b"error duplicate-root 2 0\n")
        self.invoke(shared, "compact 8 gone", b"error unknown-root 0 0\n")
        self.width = 1
        packed, current = self.compact(shared, old, 8, ["keep"])
        self.width = 2
        twin, _ = self.compact(shared, old, 8, ["keep"])
        assert (packed / IMAGE).read_bytes() == (twin / IMAGE).read_bytes()
        assert current.live.pages[1] != current.live.pages[2]
        assert current.live.pages[2] == [1, HOLE, HOLE]
        assert current.owners() == Counter({0: 2, 1: 2, 2: 1, 3: 1})
        restored, fresh = self.edit(packed, current, "restore keep", "write alias 0 79",
                                    "create fill", "write fill 0 " + "ff" * 1024)
        assert len(fresh.owners()) == 8
        self.verify_roots(restored, fresh)
        self.invoke(restored, "edit\nwrite b 512 01", b"error space 8 2\n")
        big, large = self.pack({"a": b"x" * 2049})
        self.invoke(big, "compact 8", b"error space 8 0\n")
        live, only = self.compact(big, large, 16, [])
        assert len(only.owners()) == 9
        before = self.ir
        self.ir = self.pause_ir("update", ['io(dest.rename(NEXT, IMAGE)', 'io(dest.sync(), "uncertain")'])
        try:
            for i in range(2):
                folder = self.folder()
                shutil.copyfile(shared / IMAGE, folder / IMAGE)
                self.interrupt(shared, folder, "update 2 compact 8 keep", i)
                Wire((folder / IMAGE).read_bytes(), old if i == 0 else current)
        finally:
            self.ir = before
        self.completed = 9


    def revision_inputs(self):
        original = b"abcde" + bytes(range(256))
        changed = b"aXYde" + original[5:]
        archives = {}
        model = Model({}, 2)
        model.generation, model.next_id = 4, 4
        for i, label in enumerate(["rev0", "rev1", "rev2", "live"]):
            text = original if i in (0, 3) else changed
            path = "d/x" if i < 2 else "d/y"
            inode = 2 if i < 2 else 3
            archive = b"tree 2\na 261\n" + text + f"{path} 5\nother".encode()
            archives[label] = archive
            model.roots[label] = Root(i+1, {"a": 1, "d": 0, path: inode}, {1: text, inode: b"other"},
                                      {1: [0 if i in (0, 3) else 3, 1], inode: [2 if i < 2 else 4]})
        return model, archives

    def stage10(self):
        import io
        import tarfile

        pin = "be886a527a8ae32853fd2597d39cd47e48259ec5"
        peer = self.folder()
        raw = subprocess.check_output(["git", "archive", pin, "examples/programs/patchstack",
                                       "LICENSE", "NOTICE"], timeout=30)
        with tarfile.open(fileobj=io.BytesIO(raw)) as tar:
            tar.extractall(peer, filter="data")
        program = checked_ir(peer / "examples/programs/patchstack/main.vva")
        source, store, exports = self.folder(), self.folder(), self.folder()

        def call(request, expected):
            result = subprocess.run(
                [COMPILER, "run", program, "--engine", self.engine, "--grant", f"source={source}",
                 "--grant", f"store={store}", "--grant", "input", "--grant", "out"],
                input=request, capture_output=True, check=True, timeout=WRITER_SECONDS)
            assert result.stdout == expected, (request[:80], result.stdout[:80])
            self.results += 1
            return result.stdout

        original = b"abcde" + bytes(range(256))
        (source / "a").write_bytes(original)
        (source / "d").mkdir()
        (source / "d/x").write_bytes(b"other")
        call(b"init\n", b"written 0\n")
        call(b"commit main 0 fix\nsplice a 1 2 2\nbcXY", b"written 1\n")
        call(b"commit main 1 move\nrename d/x d/y 5\nother", b"written 2\n")
        call(b"revert main 2 undo 1\n", b"written 3\n")
        model, archives = self.revision_inputs()
        for i, archive in enumerate(archives.values()):
            data = call(f"export {i}\n".encode(), archive)
            (exports / f"rev{i}").write_bytes(data)
        folder = self.invoke(exports, "history 4", b"ok 4\n", True)
        self.verify_roots(folder, model)
        smaller, _ = self.compact(folder, model, 8, ["rev0", "rev1", "rev2"])
        for label, data in archives.items():
            for src in (folder, smaller):
                self.invoke(src, "tree " + label, data)
        for raw, reason in [(archives["live"][:-1], "short-file 1"),
                            (b"tree 2\na 0\na/z 0\n", "collision 1"),
                            (b"tree 2\na 0\na 0\n", "tree-order 1")]:
            (exports / "rev3").write_bytes(raw)
            self.invoke(exports, "history 4", f"error {reason} 0\n".encode())
        self.invoke(exports, "history 5", b"error revision-count 5 0\n")
        self.peer_history = (folder, model, archives, exports)
        self.completed = 10


    def stage11(self):
        src, base = self.pack({"a": b"a\0", "b": b"hi", "z": b"unchanged"})
        after, model = self.edit(src, base, "snapshot old", "unlink a", "write b 0 58",
                                 "create c", "create q", "write q 0 0aff")
        before = b"tree 3\na 2\na\0b 2\nhiz 9\nunchanged"
        target = b"tree 4\nb 2\nXic 0\nq 2\n\n\xffz 9\nunchanged"
        head = f"changes 1 2 {digest(before)} {digest(target)}\n".encode()
        delta = (head + b"remove a 2 0\na\0edit b 2 2\nhiXiadd c 0 0\nadd q 0 2\n\n\xff")
        self.invoke(after, "changes old live", delta)
        self.invoke(after, "changes live live",
                    f"changes 1 2 {digest(target)} {digest(target)}\n".encode())
        small, _ = self.compact(after, model, 8, ["old"])
        self.invoke(small, "changes old live", delta)
        (small / "changes").write_bytes(delta)
        self.invoke(small, "apply old", target)
        self.invoke(small, "apply live", b"error change-base 0 0\n")
        for data, reason in [(delta[:-1], f"short-change {delta.index(b'add q')}"),
                             (delta.replace(b"a\0", b"xx"), f"preimage {len(head)}"),
                             (delta[:-1] + b"!", "change-target 0"),
                             (delta + b"add b 0 0\n", f"change-order {len(delta)}")]:
            (small / "changes").write_bytes(data)
            self.invoke(small, "apply old", f"error {reason} 0\n".encode())
        self.completed = 11


    def stage12(self):
        src, model = self.pack({"a": b"abc"}, 2)
        store, image = self.compact(src, model, 8, [])
        wire = Wire((store / IMAGE).read_bytes(), image)
        cursor = store / "scrub.pos"

        def do(op, expected):
            with self.writer(src, store) as p:
                answer, _ = p.communicate((op + "\n").encode(), timeout=WRITER_SECONDS)
                assert p.returncode == 0 and answer == expected, answer
                self.results += 1

        do("scrub 0", b"error scrub-limit 0 0\n")
        do("scrub 321", b"error scrub-limit 321 0\n")
        do("scrub 1", b"partial 2 0 1 8\n")
        raw = cursor.read_bytes()
        fields = struct.unpack("<8I", raw)
        assert fields[:3] == (1, 2, digest(wire.raw[:wire.base]))
        assert fields[3] + (fields[4] << 32) == (store / IMAGE).stat().st_mtime_ns
        assert fields[5:] == (1, digest(wire.raw[wire.base:wire.base+256]), digest(raw[:28]))
        cursor.write_bytes(raw[:20] + bytes(4) + raw[24:])
        do("scrub 2", b"error cursor 28 0\n")
        cursor.write_bytes(raw)
        orig = self.ir
        self.ir = self.pause_ir("scrub", ['io(dest.rename(NEXT, CURSOR)'])
        try:
            self.interrupt(src, store, "scrub 2", 0)
        finally:
            self.ir = orig
        assert cursor.read_bytes() == raw
        do("scrub 2", b"partial 2 1 3 8\n")
        do("scrub 320", b"complete 2 3 8 8\n")
        assert not cursor.exists()
        do("scrub 4", b"partial 2 0 4 8\n")
        do("update 2\nwrite a 1 44", b"ok 3\n")
        do("scrub 4", b"error stale-scrub 2 0\n")
        do("scrub reset", b"reset\n")
        do("scrub 8", b"complete 3 0 8 8\n")
        store = self.damage(wire, wire.base, b"!", False)
        do("scrub 6", b"partial 2 0 6 8\n")
        do("scrub 2", b"error payload 28 0\n")
        store = self.damage(wire, wire.base + 7*256, b"!", True)
        do("scrub 7", b"partial 2 0 7 8\n")
        do("scrub 1", b"error padding 7 0\n")
        self.completed = 12


    def request(self, src, dest, op, expected):
        with self.writer(src, dest) as p:
            reply, _ = p.communicate((op + "\n").encode(), timeout=WRITER_SECONDS)
            assert p.returncode == 0 and reply == expected, (op, reply[:100], expected)
            self.results += 1

    def stage13(self):
        src, model = self.pack({"a": b"abc", "b": b"\xff"}, 2)
        src, model = self.edit(src, model, "snapshot old", "truncate b 520", "write b 519 41")
        src, model = self.compact(src, model, 8, ["old"])
        raw = (src / IMAGE).read_bytes()
        wire = Wire(raw, model)

        def restore(data, reply):
            dest = self.folder()
            # An anonymous shmem file on a distinct device. Only the
            # descriptor crosses into the reader. No shared path needed.
            with os.fdopen(os.memfd_create("offline"), "w+b") as transport:
                assert os.fstat(transport.fileno()).st_dev != src.stat().st_dev
                transport.write(b"offline\n" + data)
                transport.seek(0)
                result = subprocess.run(self.command(src, dest), stdin=transport,
                                        env=dict(os.environ, TREE_SOURCE=str(src), TREE_DEST=str(dest)),
                                        capture_output=True, check=True, timeout=COMMAND_SECONDS)
                assert result.stdout == reply, (result.stdout, result.stderr)
            if reply.startswith(b"error"):
                assert not list(dest.iterdir())
            self.results += 1
            return dest

        dest = restore(raw, b"ok 3\n")
        assert (dest / IMAGE).read_bytes() == raw
        self.request(src, dest, "scrub 1", b"partial 3 0 1 8\n")
        self.request(src, dest, "scrub 7", b"complete 3 1 8 8\n")
        self.verify_roots(dest, model)
        restore(raw[:-1], b"error size 12 0\n")
        restore(raw[:wire.base] + b"!" + raw[wire.base+1:], b"error payload 28 0\n")
        self.completed = 13


    def mutant(self, module, before, after):
        scratch = self.folder()
        for path in HERE.glob("*.vva"):
            shutil.copyfile(path, scratch / path.name)
        file = scratch / (module + ".vva")
        text = file.read_text()
        assert text.count(before) == 1
        file.write_text(text.replace(before, after))
        return checked_ir(scratch / "main.vva")

    def stage14(self):
        source = HERE / "fixtures/settle.vva"
        subprocess.run([COMPILER, "run", checked_ir(source), "--engine", self.engine],
                       check=True, timeout=COMMAND_SECONDS)
        bad = self.folder() / "unsettled.vva"
        bad.write_text(source.read_text().replace("        p.cancel();", "        // abandoned"))
        trial = subprocess.run([COMPILER, "check", bad], capture_output=True, timeout=COMMAND_SECONDS)
        diagnostic = trial.stdout + trial.stderr
        assert trial.returncode and b":10:9: E_OBLIGATION cannot drop p" in diagnostic, diagnostic
        print(self.engine, diagnostic.splitlines()[0].decode(), flush=True)
        self.results += 2

        src, model = self.pack({"a": b"first", "b": b"share"})
        src, model = self.edit(src, model, "snapshot old", "create c", "write c 0 70726976")
        src, model = self.compact(src, model, 8, ["old"])
        wire = Wire((src / IMAGE).read_bytes(), model)

        def damaged(slot):
            dest = self.folder()
            data = bytearray(wire.raw)
            data[wire.base + BLOCK * slot] = ord("!")
            (dest / IMAGE).write_bytes(data)
            return dest

        dest = damaged(1)
        original = (dest / IMAGE).read_bytes()
        other, _ = self.edit(src, model, "write b 0 4b")
        self.request(other, dest, "mend 3 1", b"error sibling 1 0\n")
        self.request(self.folder(), dest, "mend 3 1", b"error witness 2 0\n")
        self.request(src, dest, "mend 2 1", b"error stale 3 0\n")
        self.request(src, dest, "scrub 2", b"partial 3 0 2 8\n")
        self.request(src, dest, "mend 3 1", b"error scrub-prefix 2 0\n")
        assert (dest / IMAGE).read_bytes() == original
        first = self.mutant("mend", "if *number as usize == slot {",
                            "if *number as usize == slot && changed == 0 {")
        for slot, path, labels in [(2, "c", ["live"]), (1, "b", ["live", "old"])]:
            expected = deepcopy(model)
            expected.edit([])
            for root in expected.roots.values():
                for pages in root.pages.values():
                    pages[:] = [3 if p == slot else p for p in pages]
            oracle = [model.roots[label].data[slot+1] for label in labels]
            for version in (self.ir, first):
                dest = damaged(slot)
                self.request(src, dest, "scrub 1", b"partial 3 0 1 8\n")
                previous = self.ir
                self.ir = version
                try:
                    self.request(src, dest, f"mend 3 {slot}", b"ok 4\n")
                finally:
                    self.ir = previous
                reads = [self.invoke(dest, f"at {label} get {path}", None) for label in labels]
                if version == first and slot == 1:
                    assert reads != oracle and reads == [b"share", b"!hare"], reads
                    print(self.engine, "first-only repair", reads, "expected", oracle, flush=True)
                else:
                    assert reads == oracle
                    Wire((dest / IMAGE).read_bytes(), expected)
                self.results += len(reads)
                self.request(src, dest, "scrub 8", b"error stale-scrub 3 0\n")
                self.request(src, dest, "scrub reset", b"reset\n")
                self.request(src, dest, "scrub 8", b"complete 4 0 8 8\n")
        self.completed = 14


    def stage15(self):
        subprocess.run([COMPILER, "run", checked_ir(HERE / "fixtures/family.vva"),
                        "--engine", self.engine], check=True, timeout=COMMAND_SECONDS)
        self.results += 1
        src, base = self.pack({"a": b"abc"})
        src, base = self.compact(src, base, 8, [])
        src, model = self.edit(src, base, "truncate a 2310", "snapshot old",
                               "write a 256 00", "write a 2309 41")
        self.invoke(src, "compare old live a 0 0", b"")
        self.invoke(src, "compare old live a 2309 2", b"error range 2309 0\n")
        rows = ["1 255 data data same", "256 256 hole data same"]
        rows += [f"{i*256} 256 hole hole same" for i in range(2, 9)]
        rows += ["2304 6 hole data different"]
        self.invoke(src, "compare old live a 1 2309", ("\n".join(rows) + "\n").encode())
        (src / "reference").write_bytes(model.live.data[1])
        self.invoke(src, "dense live a", b"equal 2310 7\n")
        self.invoke(src, "dense old a", b"error dense-page 9 0\n")
        (src / "reference").write_bytes(b"")
        self.invoke(src, "dense live a", b"error dense-length 2310 0\n")
        self.verify_roots(src, model)
        self.completed = 15


    def stage16(self):
        raw = bytes(range(256)) * 4
        src, model = self.pack({"a": raw})
        src, model = self.compact(src, model, 8, [])
        new, after = self.edit(src, model, "write a 255 0102", "truncate a 768",
                               "snapshot keep", "write a 600 42")
        base = (src / IMAGE).read_bytes()
        target = (new / IMAGE).read_bytes()
        (src / "next.img").write_bytes(target)
        wire = Wire(target, after)
        prefix, pool = target[:wire.base], target[wire.base:]
        head = struct.pack("<4sIII", b"RUN1", len(base), len(prefix), 2) + base + prefix
        first = struct.pack("<II", 0, 2) + pool[:512]
        last = struct.pack("<II", 3, 4) + pool[768:1024]
        stream = head + first + last
        self.invoke(src, "delta", stream)
        runs = src / "runs"
        runs.write_bytes(stream)
        result = self.invoke(src, "replay", b"ok 3\n", True)
        assert (result / IMAGE).read_bytes() == target
        self.verify_roots(result, after)
        other, other_model = self.pack({"a": b"!" + raw[1:]})
        wrong, _ = self.compact(other, other_model, 8, [])
        shutil.copyfile(runs, wrong / "runs")
        self.invoke(wrong, "replay", b"error delta-base 4 0\n")
        for data, error in [(head + first + first, "delta-run 1"),
                            (stream[:-1], f"short-field {len(stream)-256}"),
                            (stream+b"x", f"delta-trailing {len(stream)}")]:
            runs.write_bytes(data)
            self.invoke(src, "replay", f"error {error} 0\n".encode())
        self.completed = 16


    def stage17(self):
        import fcntl
        import time
        begin, model = self.pack({"a": b"A", "b": b"A"})
        src, model = self.edit(begin, model, "snapshot pin", "write a 0 42")
        src, model = self.edit(src, model, "snapshot discard", "write a 0 43")
        src, model = self.edit(src, model, "snapshot recent", "write a 0 44")
        self.invoke(src, "relocate 0 pin", b"0 0 1\n1 1 3\n3 2 1\n4 3 1\n")
        self.invoke(src, "relocate 0 pin pin", b"error pin 1 0\n")
        self.invoke(src, "relocate 0 unknown", b"error unknown-root 0 0\n")
        reference, selected = self.compact(src, model, 8, ["pin", "recent"])
        # Hold a real product reader after opening the old inode and
        # before reading any bytes. Its saved root will be dropped.
        original = self.ir
        self.ir = self.pause_ir("main", ['if words[0] == "batch" {'])
        gate = self.folder()
        with (gate / "gate0").open("wb") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            with self.writer(src, gate) as reader:
                self.ir = original
                reader.stdin.write(b"at discard get a\n")
                reader.stdin.close()
                deadline = time.monotonic() + WRITER_SECONDS
                while not (gate / "reached").exists():
                    assert time.monotonic() < deadline and reader.poll() is None
                    time.sleep(.02)
                self.request(begin, src, "update 4 retain 8 0 pin", b"ok 5\n")
                fcntl.flock(handle, fcntl.LOCK_UN)
                assert reader.wait(timeout=WRITER_SECONDS) == 0 and reader.stdout.read() == b"B"
                self.results += 1
        assert (src / IMAGE).read_bytes() == (reference / IMAGE).read_bytes()
        self.verify_roots(src, selected)
        self.invoke(src, "at discard get a", b"error unknown-root 0 0\n")
        self.completed = 17


    def stage18(self):
        src, model = self.pack({"a": b"same", "b": b"other"})
        src, model = self.edit(src, model, "snapshot keep", "write b 0 4f")
        src, model = self.compact(src, model, 8, ["keep"])
        wire = Wire((src / IMAGE).read_bytes(), model)
        table = "".join(f"{i} {inode} 0 {refs} {digest(payload.ljust(256, bytes(1)))}\n"
                        for i, inode, refs, payload in [(0, 1, 2, b"same"),
                                                        (1, 2, 1, b"other"),
                                                        (2, 2, 1, b"Other")]).encode()
        # Conflict crosses the partition. Slot 2 belongs to live/b.
        alias = self.damage(wire, wire.inodes["keep", 1] + 16, struct.pack("<H", 2))
        last = self.damage(wire, len(wire.raw)-1, b"!")
        offset = wire.inodes["keep", 1] + 16
        for folder, expected in [(src, table), (alias, f"error alias {offset} 0\n".encode()),
                                 (last, b"error padding 7 0\n")]:
            self.invoke(folder, "audit serial", expected)
            for width in (1, 2):
                self.width = width
                self.invoke(folder, "audit pair", expected)
        self.completed = 18


    def stage19(self):
        sparse, initial = self.pack({"a": b"a"}, 3)
        sparse, model = self.edit(sparse, initial, "write a 81920 42", "truncate a 98303",
                                  "snapshot first", "write a 98303 43")
        self.verify_roots(sparse, model)
        self.invoke(sparse, "edit\ntruncate a 98305", b"error range 98305 2\n")
        self.invoke(sparse, "scan", b"scan 2 2 2 2 5 3\n")
        small, short = self.compact(sparse, model, 8, ["first"])
        self.verify_roots(small, short)
        self.invoke(sparse, "compact 385", b"error capacity 385 0\n")
        self.invoke(sparse, "compact 383", b"error capacity 383 0\n")
        # Each individual file fits v2. Together they require 383 pages.
        base, state = self.pack({"a": bytes(320*256), "b": bytes(63*256)}, 3)
        wire = Wire((base / IMAGE).read_bytes(), state)
        pad = wire.inodes["live", 2] + 16 + 63*2
        for at, value, reason in [(pad, b"\xff\0", f"map-padding {pad}"),
                                  (36, 392, "pool 32"), (12, 131073, "size 12")]:
            bad = self.damage(wire, at, value)
            for op in ("check", "scan"):
                self.invoke(bad, op, f"error {reason} 0\n".encode())
        full, total = self.edit(base, state, "write b 16128 ff")
        assert len(total.owners()) == 384
        self.invoke(full, "edit\ncreate c\nwrite c 0 aa", b"error space 384 3\n")
        self.invoke(full, "get b 16128 1", b"\xff")
        self.invoke(full, "scan", b"scan 2 1 2 2 384 384\n")
        self.completed = 19


    def stage20(self):
        initial, before = self.pack({"a": b"a", "b": b"b"})
        base, state = self.compact(initial, before, 8, [])
        requests = ["write a 0 41", "write b 0 42"]
        store = self.folder()
        shutil.copyfile(base / IMAGE, store / IMAGE)
        with self.writer(base, store) as first, self.writer(base, store) as second:
            for p, edit in zip((first, second), requests):
                p.stdin.write(f"guarded 2\n{edit}\n".encode())
                p.stdin.close()
            for p in (first, second):
                assert p.wait(timeout=WRITER_SECONDS) == 0
            replies = [first.stdout.read(), second.stdout.read()]
        assert sorted(replies) == [b"error refresh 3 0\n", b"ok 3\n"]
        self.results += 2
        winner = replies.index(b"ok 3\n")
        state.edit([requests[winner]])
        self.verify_roots(store, state)
        inode = (store / "tree.lock").stat().st_ino
        fresh = self.folder()
        shutil.copyfile(store / IMAGE, fresh / IMAGE)
        loser = requests[1 - winner]
        self.request(base, store, "guarded 2\n" + loser, b"error refresh 3 0\n")
        self.request(base, store, "guarded 3\n" + loser, b"error base-generation 2 0\n")
        alternative = self.folder()
        shutil.copyfile(base / IMAGE, alternative / IMAGE)
        self.request(base, alternative, "guarded 2\n" + loser, b"ok 3\n")
        self.request(alternative, store, "guarded 3\n" + loser, b"error refresh 3 0\n")
        original = self.ir
        self.ir = self.pause_ir("update", ['io(dest.rename(NEXT, IMAGE)'])
        try:
            self.interrupt(fresh, store, "guarded 3\n" + loser, 0)
        finally:
            self.ir = original
        assert (store / IMAGE).read_bytes() == (fresh / IMAGE).read_bytes()
        self.verify_roots(store, state)
        self.request(fresh, store, "guarded 3\n" + loser, b"ok 4\n")
        state.edit([loser])
        assert (store / "tree.lock").stat().st_ino == inode
        self.verify_roots(store, state)
        self.completed = 20


    def stage21(self):
        src, initial = self.pack({"a": b"old", "b": b"common"})
        src, initial = self.edit(src, initial, "snapshot old")
        old, prior = self.compact(src, initial, 8, ["old"])
        new, after = self.edit(old, prior, "write a 0 6e6577")
        previous = (old / IMAGE).read_bytes()
        current = (new / IMAGE).read_bytes()
        wire = Wire(current, after)
        # The starting name is durable. Unsynced writes can leave separate
        # metadata and page subsets. A synced file still needs a durable name.
        def states():
            # Each phase emits a set of (visible name, optional staged
            # name) pairs. Deduplicate states reached at multiple barriers.
            stable = {(previous, None)}
            pending = {current[:cut] for cut in (0, 17, wire.base, wire.base+257)}
            # Model independent persistence of the header/roots and pool.
            pending.add(bytes(wire.base) + current[wire.base:])
            pending.add(current[:wire.base] + bytes(len(current)-wire.base))
            pending.update((current[:-1], current))
            dirty = stable | {(previous, data) for data in pending}
            # File sync orders every page and root, though the temporary
            # directory entry itself can still disappear.
            synced = stable | {(previous, current)}
            published = {(current, None)}
            renamed = synced | published
            phases = [stable, dirty, synced, renamed, published]
            assert all(body in (None, current) for _, body in synced)
            assert {image for image, _ in renamed} == {previous, current}
            assert phases[-1] == {(current, None)}
            seen = set()
            for phase in phases:
                for state in sorted(phase, key=lambda s: (s[0], s[1] is not None, s[1])):
                    if state not in seen:
                        seen.add(state)
                        yield state

        for visible, temporary in states():
            store = self.folder()
            (store / IMAGE).write_bytes(visible)
            if temporary is not None:
                (store / "tree.next").write_bytes(temporary)
            expected = prior if visible == previous else after
            self.request(src, store, "recover", f"current {expected.generation}\n".encode())
            assert (store / IMAGE).read_bytes() == visible and not (store / "tree.next").exists()
            self.verify_roots(store, expected)

        # Inject a short write into the actual writer. No rename is allowed.
        original = self.ir
        self.ir = self.mutant("update", 'io(file.write_all(bytes), "write")?;',
                               'io(file.write_all(&bytes[..17]), "write")?;')
        try:
            self.request(src, old, "update 3\nwrite a 0 6e6577", b"error staged-bytes 0 0\n")
        finally:
            self.ir = original
        assert (old / "tree.next").read_bytes() == current[:17]
        self.request(src, old, "recover", b"current 3\n")
        self.verify_roots(old, prior)
        # Even a complete staged image cannot replace a missing or bad parent.
        store = self.folder()
        (store / "tree.next").write_bytes(current)
        self.request(src, store, "recover", b"error open-image 2 0\n")
        (store / IMAGE).write_bytes(previous[:-1])
        self.request(src, store, "recover", b"error size 12 0\n")
        assert (store / "tree.next").read_bytes() == current
        self.completed = 21


    def stage22(self):
        import io
        import tarfile
        parent = "p" * 63
        leaf = "f" * 60
        path = parent + "/" + leaf
        body = b"payload\0"
        src, state = self.pack({parent: None, path: body}, 2)
        blob = self.invoke(src, "tar live", None)
        assert blob[512+345:512+408] == parent.encode()
        with tarfile.open(fileobj=io.BytesIO(blob)) as tar:
            assert tar.getnames() == [parent, path]
            assert tar.extractfile(path).read() == body
        listing = subprocess.run(["tar", "-tf", "-"], input=blob, capture_output=True,
                                 timeout=10, check=True).stdout.decode().splitlines()
        assert [p.rstrip("/") for p in listing] == [parent, path]
        self.results += 2
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode="w", format=tarfile.USTAR_FORMAT) as tar:
            directory = tarfile.TarInfo(parent)
            directory.type = tarfile.DIRTYPE
            tar.addfile(directory)
            member = tarfile.TarInfo(path)
            member.size = len(body)
            tar.addfile(member, io.BytesIO(body))
        source = self.folder()
        archive = source / "tree.tar"
        archive.write_bytes(data.getvalue())
        result = self.invoke(source, "untar", b"ok 1\n", True)
        self.verify_roots(result, state)
        archive.write_bytes(blob[:1026])
        self.invoke(source, "untar", b"error tar-short 1024 0\n")
        bad = bytearray(blob)
        bad[857:860] = b"../"
        bad[660:668] = b" " * 8
        bad[660:668] = f"{sum(bad[512:1024]):06o}\0 ".encode()
        archive.write_bytes(bad)
        self.invoke(source, "untar", b"error path 1 0\n")
        self.completed = 22


    def stage23(self):
        if hasattr(self, "peer_history"):
            all_roots, model, archives, exports = self.peer_history
        else:
            # The cumulative check also compares these inputs with real exports.
            model, archives = self.revision_inputs()
            exports = self.folder()
        for i, label in enumerate(("rev0", "rev1", "rev2", "live")):
            (exports / f"rev{i}").write_bytes(archives[label])
        if not hasattr(self, "peer_history"):
            all_roots = self.folder()
            assert self.invoke(exports, "history 4", None, True, all_roots) == b"ok 4\n"
            Wire((all_roots / IMAGE).read_bytes(), model)
        early = self.invoke(exports, "history 3", b"ok 3\n", True)
        prior = deepcopy(model)
        prior.generation = 3
        prior.roots["live"] = prior.roots.pop("rev2")
        parent, base = self.compact(early, prior, 8, ["rev0", "rev1"])
        target, final = self.compact(all_roots, model, 8, ["rev0", "rev1", "rev2"])
        shutil.copyfile(target / IMAGE, parent / "next.img")
        stream = self.invoke(parent, "delta", None)
        assert stream.startswith(b"RUN1")
        (parent / "runs").write_bytes(stream)
        store = self.folder()
        shutil.copyfile(parent / IMAGE, store / IMAGE)
        self.request(parent, store, "fetch 113", f"partial 113 {len(stream)}\n".encode())
        cursor = store / "transfer.pos"
        assert cursor.read_bytes() == stream[:113]
        original = self.ir
        self.ir = self.pause_ir("transfer", ["io(dest.rename(NEXT, CURSOR)"])
        try:
            self.interrupt(parent, store, "fetch 331", 0)
        finally:
            self.ir = original
        assert cursor.read_bytes() == stream[:113]
        self.verify_roots(store, base)
        cursor.write_bytes(b"!" + stream[1:113])
        self.request(parent, store, "fetch 331", b"error transfer-prefix 0 0\n")
        cursor.write_bytes(stream[:113])
        self.request(parent, store, "fetch 331", f"partial 444 {len(stream)}\n".encode())
        self.request(parent, store, "fetch 65536", b"ok 5\n")
        assert (store / IMAGE).read_bytes() == (target / IMAGE).read_bytes()
        assert not cursor.exists()
        self.verify_roots(store, final)
        for label, archive in archives.items():
            self.invoke(store, f"tree {label}", archive)
            missing = "d/y" if label in ("rev0", "rev1") else "d/x"
            self.invoke(store, f"at {label} get {missing}", b"error missing 2 0\n")
        self.request(parent, store, "fetch 1", b"error delta-base 4 0\n")
        self.completed = 23


    def stage24(self):
        src, start = self.pack({"a": b"same", "b": b"same"})
        src, start = self.compact(src, start, 16, [])
        store, prior = self.edit(src, start, "snapshot pin", "write b 0 42",
                                 "snapshot drop", "truncate a 821")
        target, final = self.compact(store, prior, 8, ["pin"])
        self.request(src, store, "shrink 1 16 pin", b"error shrink 16 0\n")
        self.request(src, store, "shrink 1 8 pin", b"partial 1 8\n")
        pos = store / "transfer.pos"
        raw = (store / IMAGE).read_bytes()
        output = (target / IMAGE).read_bytes()
        wire = Wire(output, final)
        first = b"SHR1" + raw + output[:wire.base+256]
        assert pos.read_bytes() == first
        self.request(src, store, "shrink 1 8 drop", b"error transfer-prefix 4096 0\n")
        original = self.ir
        self.ir = self.pause_ir("transfer", ["io(dest.rename(NEXT, CURSOR)"])
        try:
            self.interrupt(src, store, "shrink 3 8 pin", 0)
        finally:
            self.ir = original
        assert pos.read_bytes() == first
        self.verify_roots(store, prior)
        self.request(src, store, "shrink 3 8 pin", b"partial 4 8\n")
        self.request(src, store, "shrink 4 8 pin", b"ok 4\n")
        assert not pos.exists() and (store / IMAGE).read_bytes() == output
        self.verify_roots(store, final)
        self.completed = 24


    def stage25(self):
        src, model = self.pack({"a": b"a", "b": b"b"})
        src, model = self.compact(src, model, 8, [])
        previous = []
        for i in range(6):
            path = "ab"[i % 2]
            edits = ["snapshot pin", f"write {path} 0 {65+i:02x}"]
            if i:
                edits.insert(0, "drop pin")
            src, model = self.edit(src, model, *edits)
            self.verify_roots(src, model)
            free = sorted(set(range(8)) - model.owners().keys())
            self.invoke(src, "available 5", struct.pack("<5H", *free))
            self.invoke(src, "available 6", b"error space 8 0\n")
            previous.append(model.live.pages[model.live.paths[path]][0])
        assert previous == [2, 0, 1, 2, 0, 1], previous
        self.invoke(src, "available 9", b"error slot-count 9 0\n")
        self.completed = 25


    def stage26(self):
        body = b"".join(bytes([i+1]) * BLOCK for i in range(8))
        src, model = self.pack({"a": body})
        src, model = self.edit(src, model, "snapshot saved")
        sibling, model = self.compact(src, model, 8, ["saved"])
        wire = Wire((sibling / IMAGE).read_bytes(), model)
        store = self.damage(wire, len(wire.raw)-1, b"!", False)
        original = (store / IMAGE).read_bytes()
        wrong = self.damage(wire, wire.base, b"?")
        self.request(wrong, store, "mend 3 7", b"error sibling 7 0\n")
        broken = self.damage(wire, wire.base, b"?", False)
        self.request(broken, store, "mend 3 7", b"error payload 28 0\n")
        self.request(sibling, store, "scrub 7", b"partial 3 0 7 8\n")
        with (store / IMAGE).open("rb") as pinned:
            self.request(sibling, store, "mend 3 7", b"ok 4\n")
            assert pinned.read() == original
        model.edit([])
        self.verify_roots(store, model)
        self.invoke(store, "compare live saved a 1792 256", b"1792 256 data data same\n")
        self.invoke(store, "available 1", b"error space 8 0\n")
        self.completed = 26


    def stage27(self):
        full = inventory(range(1, LAST + 1))
        assert len(inventory(range(1, 27))) == 791
        assert full == set().union(*(selection(n) for n in range(1, LAST + 1)))
        self.results += 1
        for n in range(1, LAST + 1):
            assert selection(n) == inventory([n]) | set(SAMPLE.values())
        self.results += 1
        try:
            account(full, full - {"1.range-256"})
        except AssertionError as error:
            assert error.args == ({"1.range-256"}, set())
        else:
            raise AssertionError("omission passed")
        self.results += 1
        self.completed = 27


    def stage28(self):
        src, model = self.pack({"a": b"abc"})
        store, base = self.compact(src, model, 8, [])
        target, final = self.edit(store, base, "write a 1 41")
        parent = (store / IMAGE).read_bytes()
        result = (target / IMAGE).read_bytes()
        wire = Wire(result, final)
        end = 16 + len(parent)
        stream = (struct.pack("<4sIII", b"RUN1", len(parent), wire.base, 1) +
                  parent + result[:wire.base] + struct.pack("<II", 0, 1) +
                  result[wire.base:wire.base + BLOCK])
        incoming = store / "incoming.runs"
        saved = store / "received.runs"
        incoming.write_bytes(stream[:16] + b"!" + stream[17:])
        self.request(src, store, "receive 256", b"error delta-base 4 0\n")
        assert not saved.exists() or saved.stat().st_size == 0
        incoming.write_bytes(stream)
        original = self.ir
        self.ir = self.pause_ir("receive", ['io(output.sync(), "receive-sync")'])
        try:
            # Kill after appending each RUN1 section. A new opener seeks
            # directly to the saved length. No cumulative rewrite.
            at = 0
            inode = None
            for stop in (16, end, end + wire.base, end + wire.base + 8, len(stream)):
                while stop - at > BLOCK:
                    at += BLOCK
                    self.request(src, store, "receive 256", f"partial {at} {len(stream)}\n".encode())
                self.interrupt(src, store, f"receive {stop-at}", 0)
                at = stop
                inode = inode or saved.stat().st_ino
                assert saved.stat().st_ino == inode and saved.read_bytes() == stream[:at]
                assert (store / IMAGE).read_bytes() == parent
        finally:
            self.ir = original
        self.request(src, store, "receive 1", b"ok 3\n")
        assert not saved.exists() and (store / IMAGE).read_bytes() == result
        self.verify_roots(store, final)
        self.completed = 28


    def stage29(self):
        # Eight shared pages and eight private pages fill the parent.
        body = b"".join(bytes([i+1]) * BLOCK for i in range(8))
        src, base = self.pack({"a": b"x" * 2048})
        src, base = self.edit(src, base, "snapshot retire", "write a 0 " + body.hex(), "snapshot pin")
        sibling, model = self.compact(src, base, 16, ["pin", "retire"])
        assert len(model.owners()) == 16 and model.owners()[15] == 2
        store = self.folder()
        clean = (sibling / IMAGE).read_bytes()
        (store / IMAGE).write_bytes(clean)
        self.request(src, store, "shrink 1 8 pin", b"partial 1 8\n")
        prefix = (store / "transfer.pos").read_bytes()
        original = self.ir
        self.ir = self.pause_ir("transfer", ["io(dest.rename(NEXT, CURSOR)"])
        try:
            self.interrupt(src, store, "shrink 7 8 pin", 0)
        finally:
            self.ir = original
        assert (store / "transfer.pos").read_bytes() == prefix
        wire = Wire(clean, model)
        damaged = self.damage(wire, wire.base + 16 * BLOCK - 1, b"!", False)
        # Replace the pathname, leaving the reader on a clean inode.
        with (store / IMAGE).open("rb") as reader:
            (damaged / IMAGE).replace(store / IMAGE)
            before = (store / IMAGE).read_bytes()
            self.request(store, store, "mend 3 15", b"error payload 28 0\n")
            assert (store / IMAGE).read_bytes() == before
            self.request(sibling, store, "mend 3 15", b"ok 4\n")
            model.edit([])
            self.request(src, store, "shrink 7 8 pin", b"error transfer-prefix 0 0\n")
            self.verify_roots(store, model)
            self.request(src, store, "fetch reset", b"reset\n")
            target, final = self.compact(store, model, 8, ["pin"])
            self.request(src, store, "shrink 8 8 pin", b"ok 5\n")
            assert reader.read() == clean
        assert (store / IMAGE).read_bytes() == (target / IMAGE).read_bytes()
        self.verify_roots(store, final)
        self.invoke(store, "available 1", b"error space 8 0\n")
        self.completed = 29


    def stage30(self):
        src, model = self.pack({"a": b"header"})
        src, model = self.edit(src, model, "truncate a 515", "write a 514 58")
        (src / "reference").write_bytes(model.live.data[1])
        self.invoke(src, "dense live a", b"equal 515 1\n")
        self.invoke(src, "compare live live a 255 260",
                    b"255 1 data data same\n256 256 hole hole same\n512 3 data data same\n")
        (src / "reference").write_bytes(model.live.data[1][:-1] + b"Y")
        self.invoke(src, "dense live a", b"error dense-page 2 0\n")
        self.invoke(src, "get a 511 4", b"\0\0\0X")
        self.completed = 30


    def stage31(self):
        import io
        import tarfile
        pin = "781f769b7be5292659579e4d8503ee23f031be58"
        peer = self.folder()
        raw = subprocess.check_output(["git", "archive", pin, "examples/programs/patchstack",
                                       "LICENSE", "NOTICE"], timeout=30)
        with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
            archive.extractall(peer, filter="data")
        root = peer / "examples/programs/patchstack"
        shutil.copyfile(HERE / "fixtures/peer.vva", root / "peer.vva")
        library = HERE / "references.vva"
        shutil.copyfile(library, root / library.name)
        assert (root / library.name).read_bytes() == library.read_bytes()
        peer_run = subprocess.run([COMPILER, "run", checked_ir(root / "peer.vva"),
                                   "--engine", self.engine, "--grant", "out"],
                                  check=True, capture_output=True, timeout=WRITER_SECONDS)
        assert peer_run.stdout == b"2 1 0\n1 0 0\n0 0 0\n", peer_run.stdout
        self.results += 1

        src, model = self.pack({"a": b"shared", "b": b"private"})
        src, model = self.edit(src, model, "snapshot first", "unlink b", "snapshot second",
                               "unlink a")
        # The ordinary allocator and the retirement forecast must agree.
        original = self.ir
        wrong = self.mutant("references", "self.counts[i] -= 1;", "self.counts[i] = 0;")
        for label in ("first", "second"):
            after = deepcopy(model)
            after.edit(["drop " + label])
            free = sorted(set(model.owners()) - set(after.owners()))
            expected = b"".join(struct.pack("<H", n) for n in free)
            for version in (original, wrong):
                self.ir = version
                try:
                    self.invoke(src, f"release {label}", expected)
                except AssertionError as error:
                    assert label == "first" and version == wrong
                    assert error.args[0] == ("release first", b"\0\0\1\0", b"\1\0")
                    print(self.engine, "first removal freed shared slot 0", flush=True)
                    self.results += 1
                else:
                    assert version == original or label == "second"
                finally:
                    self.ir = original
            src, model = self.edit(src, model, "drop " + label)
            Wire((src / IMAGE).read_bytes(), model)
            self.invoke(src, "available 1", struct.pack("<H", model.free()))
            if label == "first":
                self.invoke(src, "at second get a", b"shared")
        self.completed = 31


    def stage32(self):
        src, model = self.pack({"a": b"A"})
        for label in ("early", "middle", "recent"):
            src, model = self.edit(src, model, f"snapshot {label}", "write a 0 42")
        src, model = self.edit(src, model, "write a 0 43")
        for remove in (None, "middle", "early", "recent"):
            if remove:
                src, model = self.edit(src, model, "drop " + remove)
            answer = bytearray()
            for pin, age in ((2, 1), (3, 0)):
                for label, root in model.roots.items():
                    if root.generation == pin or model.generation - root.generation <= age:
                        answer += f"{pin} {label} {root.generation}\n".encode()
            self.invoke(src, "policies 2 1 3 0", bytes(answer))
            self.verify_roots(src, model)
        self.completed = 32


    def stage33(self):
        src, model = self.pack({"a": b"abcdef"})
        src, model = self.edit(src, model, "truncate a 517", "snapshot old",
                               "write a 515 7879")
        for label in ("old", "live"):
            root = model.roots[label]
            expected = bytearray()
            for i, slot in enumerate(root.pages[1]):
                data = root.data[1][i*BLOCK:(i+1)*BLOCK]
                expected += struct.pack("<HH", slot, len(data)) + data
            self.invoke(src, f"copy {label} a 1", bytes(expected))
            self.invoke(src, f"copy {label} a 2", bytes(expected))
        self.invoke(src, "copy live a 0", b"error chunk 0 0\n")
        self.verify_roots(src, model)
        self.completed = 33


    def stage34(self):
        src, model = self.pack({"a": b"a" * 2048})
        src, model = self.edit(src, model, "snapshot pin")
        for capacity in (8, 16):
            witness, before = self.compact(src, model, capacity, ["pin"])
            wire = Wire((witness / IMAGE).read_bytes(), before)
            store = self.damage(wire, wire.base + 7 * BLOCK, b"!", False)
            selector = store / IMAGE
            original = selector.read_bytes()
            inode = selector.stat().st_ino
            self.request(witness, store, "rescue 2 7", b"error witness-generation 3 0\n")
            if capacity == 8:
                self.request(witness, store, "rescue 3 7", b"error no-spare 8 0\n")
            assert selector.stat().st_ino == inode and selector.read_bytes() == original
            if capacity == 16:
                self.request(witness, store, "rescue 3 7", b"ok 4\n")
                before.edit([])
                for root in before.roots.values():
                    root.pages[1][7] = 8
                self.verify_roots(store, before)
        self.completed = 34


    def stage35(self):
        import time
        src, model = self.pack({"a": bytes(range(256)) * 3}, 3)
        src, model = self.edit(src, model, "snapshot old", "write a 300 aa",
                               "snapshot later", "truncate a 512")
        wire = Wire((src / IMAGE).read_bytes(), model)
        (src / "mirror").write_bytes(wire.raw)
        counts = model.owners()
        entry = HERE / "parallel.vva"
        program = checked_ir(entry)
        overlap = self.folder()
        for module in HERE.glob("*.vva"):
            shutil.copyfile(module, overlap / module.name)
        bad = overlap / entry.name
        change = "scan(table, pool, witness, 1, right)"
        assert bad.read_text().count(change) == 1
        bad.write_text(bad.read_text().replace(change, change.replace("right", "left")))
        reject = subprocess.run([COMPILER, "check", bad], capture_output=True, timeout=COMMAND_SECONDS)
        diagnostic = reject.stdout + reject.stderr
        print(self.engine, diagnostic[:450], flush=True)
        line = bad.read_text().split("scan(table, pool, witness, 1, left)")[0].count("\n") + 1
        assert reject.returncode and f"parallel.vva:{line}:39: E_BORROW".encode() in diagnostic
        assert b"left.* conflicts with exclusive borrow" in diagnostic
        assert f"created at {line-1}:39".encode() in diagnostic
        self.results += 1
        for width in (1, 2):
            grants = ["--grant", "out", "--grant", f"source={src}", "--grant", f"threads={width}"]
            if self.engine == "native":
                binary = self.work / f"scan-{width}"
                subprocess.run([COMPILER, "build", program, "-o", binary, *grants],
                               check=True, timeout=COMMAND_SECONDS)
                command = [binary]
            else:
                command = [COMPILER, "run", program, "--engine", "interpreter", *grants]
            peak = 1
            for damage in ([], [2, 1, 378]):
                data = bytearray(wire.raw)
                for slot in damage:
                    data[wire.base + slot * BLOCK + 10] ^= 1
                (src / IMAGE).write_bytes(data)
                first = min(damage, default=model.capacity)
                rows = "".join(f"{i} {counts[i]}\n" for i in range(model.capacity))
                expected = f"first {first}\n".encode() + rows.encode()
                with subprocess.Popen(command, stdout=subprocess.PIPE) as child:
                    try:
                        if self.engine == "native":
                            deadline = time.monotonic() + COMMAND_SECONDS
                            tasks = Path(f"/proc/{child.pid}/task")
                            while child.poll() is None:
                                assert time.monotonic() < deadline
                                try:
                                    peak = max(peak, len(os.listdir(tasks)))
                                except FileNotFoundError:
                                    break
                        answer, _ = child.communicate(timeout=COMMAND_SECONDS)
                    finally:
                        if child.poll() is None:
                            child.kill()
                            child.wait(timeout=10)
                    assert child.returncode == 0 and answer == expected, answer[:100]
                self.results += 1
            if self.engine == "native":
                print(f"threads={width} peak={peak}", flush=True)
                assert peak == width
        self.completed = 35


    def stage36(self):
        src, model = self.pack({"a": b"pin"})
        witness, model = self.edit(src, model, "snapshot fixed")
        changed, later = self.edit(witness, model, "drop fixed")
        changed_raw = (changed / IMAGE).read_bytes()
        self.request(witness, changed, "rescue 2 0", b"error pins-changed 3 0\n")
        assert (changed / IMAGE).read_bytes() == changed_raw
        self.verify_roots(changed, later)
        wire = Wire((witness / IMAGE).read_bytes(), model)
        store = self.damage(wire, wire.base, b"?", False)
        self.request(witness, store, "rescue 2 0", b"ok 3\n")
        model.edit([])
        for root in model.roots.values():
            root.pages[1][0] = 1
        self.verify_roots(store, model)
        for mistake in ("plan.destination = slot;",
                        "let forged = crate::rescue::Plan { destination: slot, pins: Vec::new() };"):
            scratch = self.folder()
            for path in HERE.glob("*.vva"):
                shutil.copyfile(path, scratch / path.name)
            publisher = scratch / "update.vva"
            source = publisher.read_text()
            marker = "        let current = decode::prefix(&bad)?;"
            assert source.count(marker) == 1
            line = source[:source.index(marker)].count("\n") + 1
            publisher.write_text(source.replace(marker, "        " + mistake + "\n" + marker))
            trial = subprocess.run([COMPILER, "check", scratch / "main.vva"],
                                   capture_output=True, timeout=COMMAND_SECONDS)
            report = trial.stdout + trial.stderr
            print(self.engine, report[:350], flush=True)
            assert trial.returncode and f"update.vva:{line}:".encode() in report
            assert b"E_SEAL only the defining unit" in report and b"rescue::Plan" in report
            self.results += 1
        self.completed = 36


    def stage37(self):
        src, model = self.pack({"a": b"full" * 512})
        src, model = self.edit(src, model, "snapshot saved")
        src, model = self.compact(src, model, 8, ["saved"])
        self.invoke(src, "available 0", b"")
        self.invoke(src, "available 1", b"error space 8 0\n")
        self.invoke(src, "available 9", b"error slot-count 9 0\n")
        driver = (HERE / "fixtures/contract.vva").read_text()
        module = (HERE / "capacity.vva").read_text()
        for case in ("pass", "static", "dynamic", "double"):
            scratch = self.folder()
            entry = scratch / "contract.vva"
            source = driver
            body = module
            if case == "static":
                source = source.replace("free(8, 8", "free(9, 8")
            if case == "dynamic":
                source = source.replace("free(1, 8", "free(9, 8")
            if case == "double":
                body = body.replace("occupied += 1;", "occupied += count;")
            entry.write_text(source)
            (scratch / "capacity.vva").write_text(body)
            command = ([COMPILER, "check", entry] if case == "static" else
                       [COMPILER, "run", checked_ir(entry), "--engine", self.engine])
            run = subprocess.run(command, capture_output=True, timeout=COMMAND_SECONDS)
            report = run.stdout + run.stderr
            print(self.engine, case, report[:450], flush=True)
            if case == "pass":
                assert run.returncode == 0 and not report
            else:
                assert run.returncode
                if case == "static":
                    assert b"contract.vva:5:16: E_CONTRACT cannot prove precondition" in report
                    assert b"`capacity::free`: arg0 <= arg1" in report
                    assert b"capacity.vva:3:1" in report
                elif case == "dynamic":
                    assert b"capacity.vva:3:" in report and b"R0009" in report
                    assert b"precondition failed" in report
                else:
                    assert b"capacity.vva:4:" in report and b"R0010" in report
                    assert b"postcondition failed" in report
            self.results += 1
        self.completed = 37


    def stage38(self):
        src, model = self.pack({"a": b"head"})
        src, model = self.edit(src, model, "write a 512 41424344454647", "snapshot long",
                               "truncate a 516", "snapshot short")
        self.invoke(src, "reshape a 517 770 8 long short", b"error reshape 517 0\n")
        dest = self.invoke(src, "reshape a 514 770 8 long short", b"ok 3\n", True)
        model.edit(["truncate a 514", "truncate a 770"])
        model.version, model.capacity = 2, 8
        self.verify_roots(dest, model)
        for label, length in (("long", 519), ("short", 516), ("live", 770)):
            data = model.roots[label].data[1]
            assert len(data) == length
            self.invoke(dest, f"tree {label}", f"tree 1\na {length}\n".encode() + data)
            self.invoke(dest, f"at {label} get a {length} 1",
                        f"error range {length} 0\n".encode())
        assert model.live.data[1][512:] == b"AB" + bytes(256)
        self.completed = 38


    def stage39(self):
        model, archives = self.revision_inputs()
        exports = self.folder()
        for i, data in enumerate(archives.values()):
            (exports / f"rev{i}").write_bytes(data)
        prior = deepcopy(model)
        prior.generation = 3
        prior.roots["live"] = prior.roots.pop("rev2")
        early = self.invoke(exports, "history 3", b"ok 3\n", True)
        all_roots = self.invoke(exports, "history 4", b"ok 4\n", True)
        store, before = self.compact(early, prior, 8, ["rev0", "rev1"])
        # Omit rev1 and rev2. The repeated first object remains shared
        # between rev0 and live while the renamed path moves down a slot.
        target, final = self.compact(all_roots, model, 8, ["rev0"])
        assert before.live.pages[3] == [4] and final.live.pages[3] == [3]
        assert final.live.pages[1] == final.roots["rev0"].pages[1]
        raw = (store / IMAGE).read_bytes()
        output = (target / IMAGE).read_bytes()
        (store / "next.img").write_bytes(output)
        stream = self.invoke(store, "delta", None)
        assert stream[:4] == b"RUN1"
        (exports / "runs").write_bytes(stream)
        self.request(exports, store, "fetch 37", f"partial 37 {len(stream)}\n".encode())
        lock = (store / "tree.lock").stat().st_ino
        original = self.ir
        self.ir = self.pause_ir("update", ["io(dest.rename(NEXT, IMAGE)"])
        try:
            self.interrupt(exports, store, "fetch 65536", 0)
        finally:
            self.ir = original
        assert (store / "tree.next").read_bytes() == output
        assert (store / "transfer.pos").read_bytes() == stream
        assert (store / IMAGE).read_bytes() == raw
        self.verify_roots(store, before)
        with (store / IMAGE).open("rb") as pinned:
            self.request(exports, store, "fetch 65536", b"ok 5\n")
            assert (store / "tree.lock").stat().st_ino == lock
            assert (store / IMAGE).read_bytes() == output
            self.verify_roots(store, final)
            for label in ("rev0", "live"):
                self.invoke(store, f"tree {label}", archives[label])
            self.invoke(store, "release rev0", struct.pack("<H", 2))
            self.request(exports, store, "update 5\ndrop rev0", b"ok 6\n")
            final.edit(["drop rev0"])
            self.verify_roots(store, final)
            self.invoke(store, "available 1", struct.pack("<H", 2))
            assert pinned.read() == raw
        self.completed = 39


    def stage40(self):
        src, model = self.pack({"a": b"shared", "b": b"pair", "c": b"only"})
        src, model = self.edit(src, model, "snapshot first", "unlink c", "snapshot second",
                               "unlink b", "snapshot third")
        self.invoke(src, "release first first", b"error duplicate-root 1 0\n")
        self.invoke(src, "release first live", b"error live-root 0 0\n")
        self.invoke(src, "release second absent", b"error unknown-root 0 0\n")
        for labels in ("first second", "second first", "first third", "third second first"):
            after = deepcopy(model)
            after.edit(["drop " + label for label in labels.split()])
            freed = sorted(set(model.owners()) - set(after.owners()))
            expected = b"".join(struct.pack("<H", slot) for slot in freed)
            self.invoke(src, "release " + labels, expected)
        src, model = self.edit(src, model, "drop second", "drop first")
        self.verify_roots(src, model)
        self.completed = 40


# Each legacy ID is its checkpoint and original result ordinal. A batch
# contributes one result per query. Freeze the three cross-stage probes.
COUNTS = (0, 14, 13, 20, 60, 33, 23, 38, 34, 57, 40, 20, 20, 18, 43,
          15, 18, 25, 17, 27, 22, 78, 8, 49, 30, 54, 15, 3, 22, 26, 6, 12, 26, 10, 17, 7, 12, 13, 14, 39, 13)
LAST = len(COUNTS) - 1
SAMPLE = {1: "1.pack", 9: "1.get-z-255-2", 10: "1.range-256"}


def ids(stage, count):
    return {SAMPLE[i] if stage == 1 and i in SAMPLE else f"{stage}.{i}"
            for i in range(1, count + 1)}


def inventory(stages):
    return set().union(*(ids(n, COUNTS[n]) for n in stages))


def selection(stage):
    return inventory([stage]) | set(SAMPLE.values())


def account(expected, observed):
    if expected != observed:
        raise AssertionError(expected - observed, observed - expected)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    mode = parser.add_mutually_exclusive_group(required=True)
    for flag in ("--through", "--stage"):
        mode.add_argument(flag, type=int, choices=range(1, LAST + 1))
    args = parser.parse_args()
    stages = [args.stage] if args.stage else range(1, args.through + 1)
    expected = selection(args.stage) if args.stage else inventory(stages)
    observed = set()
    scope = f"stage-{args.stage}" if args.stage else f"through-{args.through}"
    TARGET.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=TARGET) as work:
        suite = None
        try:
            suite = Suite(args.engine, Path(work))
            if args.stage and args.stage != 1:
                observed.update(suite.stage1(sample=True))
                account(set(SAMPLE.values()), observed)
                assert suite.results == len(SAMPLE)
            for n in stages:
                before = suite.results
                getattr(suite, f"stage{n}")()
                assert suite.completed == n
                actual = ids(n, suite.results - before)
                account(inventory([n]), actual)
                observed.update(actual)
                print(args.engine, "stage", n, "results", len(actual), flush=True)
            account(expected, observed)
            assert suite.results == len(observed)
        except Exception as exc:
            results = suite.results if suite else 0
            print(f"{args.engine} {scope} expected={len(expected)} completed={len(observed)} "
                  f"results={results} failed {exc}")
            raise
        print(f"{args.engine} {scope} expected={len(expected)} completed={len(observed)} "
              f"results={suite.results} complete")


if __name__ == "__main__":
    main()
