"""Independent byte oracle. Run from the valvalia worktree root."""
import argparse
import fcntl
import signal
import struct
from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
COMPILER = os.environ["VALVALIA_COMPILER"]
TARGET = Path("target").resolve() / "patchstack"
TARGET.mkdir(parents=True, exist_ok=True)


def emit(program):
    digest = hashlib.sha256(Path(COMPILER).read_bytes())
    digest.update(os.fsencode(program.resolve() / "main.vva") + b"\0")
    for path in sorted(program.glob("*.vva")):
        digest.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    ir = TARGET / (digest.hexdigest() + ".vvair")
    if not ir.exists():
        tmp = ir.with_suffix(".part")
        subprocess.run([COMPILER, "ir", program / "main.vva", "-o", tmp],
                       timeout=180, check=True)
        tmp.replace(ir)
    return ir


def walk(source):
    return {f.relative_to(source).as_posix(): f.read_bytes()
            for f in source.rglob("*") if f.is_file()}


def archive(files, bodies=True):
    rows = [f"tree {len(files)}\n".encode()]
    for name, data in sorted(files.items()):
        rows.append(f"{name} {len(data)}\n".encode())
        if bodies:
            rows.append(data)
    return b"".join(rows)


def record(op, path, old=b"", new=b"", offset=0, dest=""):
    if op == "splice":
        head = f"splice {path} {offset} {len(old)} {len(new)}"
    elif op == "create":
        head = f"create {path} {len(new)}"
    elif op == "remove":
        head = f"remove {path} {len(old)}"
    else:
        head = f"rename {path} {dest} {len(old)}"
    return (head + "\n").encode() + old + new


def splices(data, changes):
    chunks = []
    end = 0
    for pos, old, new in sorted(changes):
        assert end <= pos and data[pos:pos + len(old)] == old
        chunks.extend([data[end:pos], new])
        end = pos + len(old)
    return b"".join(chunks) + data[end:]


def mutation(program):
    clone = program / "mutant"
    clone.mkdir()
    for path in HERE.glob("*.vva"):
        shutil.copy(path, clone)
    target = clone / "validate.vva"
    text = target.read_text()
    comparison = "actual != edit.before.as_slice()"
    assert text.count(comparison) == 1
    target.write_text(text.replace(comparison, "actual.len() != edit.before.len()"))
    return emit(clone)


class Oracle:
    """Independent complete trees and action receipts, indexed separately."""

    def __init__(self, test, root=None):
        self.test = test
        self.patches = {}
        if root is not None:
            test.reset()
            for name, data in root.items():
                path = test.source / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            test.expect(b"init\n", b"written 0\n")
        self.trees = [test.fixture() if root is None else root.copy()]
        self.parents = [0]
        self.descriptions = [b"0 0 init 0\n"]
        self.branches = {"main": 0}
        self.actions = {}

    def accept(self, key, request, reply):
        assert key not in self.actions
        self.test.expect(request, reply)
        self.actions[key] = request, reply

    def fork(self, key, name, source="main"):
        tip = self.branches[source]
        request = f"fork {source} {tip} {key} {name}\n".encode()
        self.accept(key, request, f"forked {name} {tip}\n".encode())
        self.branches[name] = tip

    def change(self, key, branch, tree, patch=b"", operation="commit", source=0):
        parent = self.branches[branch]
        rev = len(self.trees)
        suffix = "" if operation == "commit" else f" {source}"
        header = f"{operation} {branch} {parent} {key}{suffix}\n".encode()
        self.accept(key, header + patch, f"written {rev}\n".encode())
        self.trees.append(tree.copy())
        self.branches[branch] = rev
        self.parents.append(parent)
        self.descriptions.append(f"{rev} {parent} {operation} {source}\n".encode())

    def derived(self, key, branch, request, tree, patch, source=0):
        parent = self.branches[branch]
        rev = len(self.trees)
        op = request.split()[0].decode()
        self.accept(key, request, f"written {rev}\n".encode())
        self.patches[rev] = patch
        self.trees.append(tree.copy())
        self.branches[branch] = rev
        self.parents.append(parent)
        self.descriptions.append(f"{rev} {parent} {op} {source}\n".encode())

    def reopened(self):
        self.test.close()
        self.test.expect(b"bundle\n", self.bundle())
        self.test.expect(b"snapshots\n", self.snapshots())
        assert walk(self.test.store) == self.storage()

    def history(self, branch):
        rev = self.branches[branch]
        result = []
        while True:
            result.append(self.descriptions[rev])
            if rev == 0:
                return b"".join(result)
            rev = self.parents[rev]

    def verify(self):
        for rev, tree in enumerate(self.trees):
            self.test.expect(f"export {rev}\n".encode(), archive(tree))
        for branch, rev in self.branches.items():
            self.test.expect(f"tip {branch}\n".encode(), f"tip {rev}\n".encode())
            self.test.expect(f"log {branch}\n".encode(), self.history(branch))

    def summary(self):
        return f"verified {len(self.trees)} {len(self.branches)} {len(self.actions)}\n".encode()

    def snapshots(self):
        out = [self.summary()]
        for line, tree in zip(self.descriptions, self.trees):
            out.extend([line, archive(tree)])
        for name in self.branches:
            chain = self.history(name).splitlines()
            out.append(f"branch {name} {len(chain)}\n".encode())
            out.extend(row.split()[0] + b"\n" for row in chain)
        return b"".join(out)

    def heads(self):
        return f"heads {len(self.branches)}\n".encode() + b"".join(
            f"{branch} {rev}\n".encode() for branch, rev in self.branches.items())

    def bundle(self):
        n = len(self.actions)
        out = [f"stack 1 {n}\n".encode(), archive(self.trees[0])]
        forward = {}
        backward = {}
        rev = 0
        for request, reply in self.actions.values():
            out.extend([f"action {len(request)}\n".encode(), request, reply])
            line, patch = request.split(b"\n", 1)
            op = line.split()[0]
            if op == b"fork":
                continue
            rev += 1
            if op in [b"pick", b"revert"]:
                source = int(line.split()[-1])
                patch = (forward if op == b"pick" else backward)[source]
            if rev in self.patches:
                patch = self.patches[rev]
            forward[rev] = patch
            old = self.trees[self.parents[rev]]
            back = reverse_patch(old, self.trees[rev], patch)
            backward[rev] = back
            out.extend([self.descriptions[rev], f"inverse {len(back)}\n".encode(),
                        back, archive(self.trees[rev])])
        out.extend([self.heads(), f"end {rev + 1} {n}\n".encode()])
        return b"".join(out)


    def storage(self):
        pool = {}
        rows = []

        def references(tree):
            rows.append(f"tree {len(tree)}\n".encode())
            for path, body in sorted(tree.items()):
                i = pool.setdefault(body, len(pool))
                rows.append(f"{path} {i}\n".encode())

        references(self.trees[0])
        for request, reply in self.actions.values():
            rows.extend([f"action {len(request)}\n".encode(), request, reply])
            if reply.startswith(b"written "):
                references(self.trees[int(reply.split()[1])])
        rows.extend([self.heads(), f"end {len(self.trees)} {len(self.actions)}\n".encode()])
        result = {"lock": b""}
        prefix = [f"refs 1 {len(self.actions)} {len(pool)}\n".encode()]
        for body, i in pool.items():
            name = blob(i, body)
            prefix.append(name.encode() + b"\n")
            result[name] = body
        result["history"] = b"".join(prefix + rows)
        return result


def blob(i, body):
    value = 0
    for byte in body:
        value = (value * 251 + byte) % 10000019
    return f"blob-{i}-{len(body)}-{value}"


def reverse_patch(base, result, patch):
    """Decode the edit grammar independently and verify both full trees."""
    tree = base.copy()
    inverse = []
    groups = {}
    while patch:
        line, patch = patch.split(b"\n", 1)
        op, name, *args = line.decode().split()
        if op == "splice":
            pos, before, after = map(int, args)
            n = before + after
            groups.setdefault(name, []).append((pos, patch[:before], patch[before:n]))
        else:
            n = int(args[-1])
            if op == "create":
                assert name not in base
                tree[name] = patch[:n]
                inverse.append(record("remove", name, patch[:n]))
            elif op == "remove":
                assert tree.pop(name) == patch[:n]
                inverse.append(record("create", name, new=patch[:n]))
            else:
                assert op == "rename" and args[0] not in base
                assert tree.pop(name) == patch[:n]
                tree[args[0]] = patch[:n]
                inverse.append(record("rename", args[0], patch[:n], dest=name))
        patch = patch[n:]
    for name, changes in sorted(groups.items()):
        tree[name] = splices(base[name], changes)
        delta = 0
        reverse = {}
        for offset, old, new in sorted(changes):
            where = offset + delta
            a, b = reverse.get(where, (b"", b""))
            reverse[where] = (a + new, b + old)
            delta += len(new) - len(old)
        restore = [(pos, a, b) for pos, (a, b) in reverse.items()]
        assert splices(result[name], restore) == base[name]
        inverse.extend(record("splice", name, a, b, pos) for pos, a, b in restore)
    assert tree == result
    return b"".join(inverse)


def boundary_bundle():
    # Independent input with 64 tiny revisions and eight branch heads.
    changes = []
    snapshots = []
    for i in range(1, 8):
        changes.append((f"fork main 0 f{i} b{i}\n".encode(), f"forked b{i} 0\n".encode()))
    for i in range(64):
        tree = archive({"x": bytes([i])})
        snapshots.append(tree)
        if i:
            before, after = bytes([i - 1]), bytes([i])
            edit = record("splice", "x", before, after)
            inverse = record("splice", "x", after, before)
            request = f"commit main {i - 1} c{i}\n".encode() + edit
            result = f"written {i}\n{i} {i - 1} commit 0\ninverse {len(inverse)}\n".encode()
            changes.append((request, result + inverse + tree))
    out = [b"stack 1 70\n", snapshots[0]]
    for request, result in changes:
        out.extend([f"action {len(request)}\n".encode(), request, result])
    out.append(b"heads 8\nmain 63\n")
    out.extend(f"b{i} 0\n".encode() for i in range(1, 8))
    out.append(b"end 64 70\n")
    expected = [b"verified 64 8 70\n0 0 init 0\n", snapshots[0]]
    for i in range(1, 64):
        expected.extend([f"{i} {i - 1} commit 0\n".encode(), snapshots[i]])
    expected.append(b"branch main 64\n")
    expected.extend(f"{i}\n".encode() for i in reversed(range(64)))
    expected.extend(f"branch b{i} 1\n0\n".encode() for i in range(1, 8))
    return b"".join(out), b"".join(expected)


class Test:
    def __init__(self, root, engine):
        self.root = root
        self.engine = engine
        self.width = 1
        self.count = 0
        self.process = None
        self.ir = emit(HERE)
        self.reset()

    def reset(self):
        self.source = self.root / "source"
        self.store = self.root / "store"
        for path in (self.source, self.store):
            path.mkdir(mode=0o700, exist_ok=True)
            for child in path.iterdir():
                if child.is_dir() and not child.is_symlink():
                    shutil.rmtree(child)
                else:
                    child.unlink()

    def command(self):
        return [COMPILER, "run", self.ir, "--engine", self.engine,
                "--grant", f"source={self.source}", "--grant", f"store={self.store}",
                "--grant", "input", "--grant", "out", "--grant", f"threads={self.width}"]

    def once(self, request):
        return subprocess.run(self.command(), input=request, stdout=subprocess.PIPE,
                              check=True, timeout=100).stdout

    def close(self):
        proc = self.process
        if proc is not None:
            self.process = None
            try:
                proc.stdin.close()
                assert proc.wait(timeout=45) == 0
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
                proc.stdout.close()

    def run(self, request):
        if self.process is None or self.current != self.ir:
            self.close()
            self.current = self.ir
            self.process = subprocess.Popen(self.command() + ["--entry", "stream"],
                                            stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        proc = self.process
        signal.alarm(600)
        try:
            proc.stdin.write(struct.pack("<I", len(request)) + request)
            proc.stdin.flush()
            size, = struct.unpack("<I", proc.stdout.read(4))
            answer = proc.stdout.read(size)
            assert len(answer) == size
            return answer
        except BaseException:
            proc.kill()
            proc.wait()
            self.process = None
            raise
        finally:
            signal.alarm(0)

    def expect(self, request, expected):
        actual = self.run(request)
        if actual != expected:
            raise AssertionError((request[:80], actual[:120], expected[:120]))
        self.count += 1

    def rejected_init(self, error):
        actual = self.run(b"init\n")
        assert actual.startswith(b"error " + error + b" "), actual
        assert walk(self.store) == {"lock": b""}
        self.count += 1

    def stage1(self):
        shutil.copytree(HERE / "fixture", self.source, dirs_exist_ok=True)
        deep = self.source / "x/y/z"
        deep.mkdir(parents=True)
        (deep / "binary").write_bytes(bytes(range(256)))
        tree = walk(self.source)
        self.expect(b"init\n", b"written 0\n")
        self.expect(b"init\n", b"error exists 0\n")
        self.expect(b"export 0\n", archive(tree))
        self.expect(b"list 0\n", archive(tree, False))
        for name, data in tree.items():
            self.expect(f"show 0 {name}\n".encode(), data)
        assert tree == walk(self.source)
        self.reset()
        (self.source / "bad name").touch()
        self.rejected_init(b"path")
        self.reset()
        (self.source / "link").symlink_to("missing")
        self.rejected_init(b"io")
        self.reset()
        (self.source / "a/b/c/d").mkdir(parents=True)
        self.rejected_init(b"depth")
        self.reset()
        for i in range(33):
            (self.source / str(i)).touch()
        self.rejected_init(b"files")
        (self.source / "32").unlink()
        (self.source / "0").write_bytes(b"x" * 81921)
        self.rejected_init(b"size")
        for size in (81920, 65537):
            (self.source / "0").write_bytes(b"x" * size)
            self.expect(b"init\n", b"written 0\n")
            self.expect(b"export 0\n", archive(walk(self.source)))
            for item in self.store.iterdir():
                item.unlink()
        (self.source / "0").write_bytes(b"x" * 65536)
        self.expect(b"init\n", b"written 0\n")
        self.expect(b"export 0\n", archive(walk(self.source)))

    def fixture(self):
        self.reset()
        shutil.copytree(HERE / "fixture", self.source, dirs_exist_ok=True)
        self.expect(b"init\n", b"written 0\n")
        return walk(self.source)

    def wrong(self):
        self.fixture()

        def change(old):
            return b"commit main 0 probe\n" + record("splice", "a", old, b"Q", 1)

        reply = self.run(change(b"XX"))
        tip = self.run(b"tip main\n")
        current = tip.split()[1]
        data = self.run(b"show " + current + b" a\n")
        expected = (b"error preimage 0\n", b"tip 0\n", b"abcde")
        observed = reply, tip, data
        print(self.engine, "XX", observed, "oracle", observed == expected)
        if observed != expected:
            raise AssertionError(observed)
        self.count += 3
        self.expect(change(b"bc"), b"written 1\n")
        self.expect(b"tip main\n", b"tip 1\n")
        self.expect(b"show 1 a\n", b"aQde")

    def controls(self):
        forget = HERE / "controls/forget.vva"
        cancel = HERE / "controls/cancel.vva"
        refused = subprocess.run([COMPILER, "check", forget], capture_output=True, timeout=90)
        assert refused.returncode and b":9:15: E_OBLIGATION cannot drop tx" in refused.stderr, refused
        subprocess.run([COMPILER, "run", cancel, "--engine", self.engine], check=True, timeout=90)
        self.count += 2
        self.wrong()
        original = self.ir
        self.ir = mutation(self.root)
        try:
            self.wrong()
        except AssertionError as wrong:
            assert wrong.args == ((b"written 1\n", b"tip 1\n", b"aQde"),), wrong
            self.count += 1
        else:
            raise AssertionError("length-only mutation survived")
        self.ir = original

    def stage2(self):
        self.controls()
        tree = self.fixture()
        before = walk(self.store)
        create = record("create", "new/x", new=b"\x00\n")
        remove = record("remove", "empty")
        rename = record("rename", "nested/copy", b"abcde", dest="moved")
        header = b"commit main 0 multi\n"
        batch = header + create + remove + rename
        self.expect(batch + record("splice", "a", b"XX", b"Q", 1), b"error preimage 3\n")
        self.expect(b"tip main\n", b"tip 0\n")
        self.expect(b"export 0\n", archive(tree))
        hunk = record("splice", "a", b"abc", b"x")
        insert = record("splice", "a", b"", b"X", 1)
        cases = [
            (hunk + insert, b"overlap 1"),
            (insert * 2, b"overlap 1"),
            (rename + record("splice", "nested/copy", b"a", b"Y"), b"mixed 1"),
            (record("create", "a/b"), b"collision 1"),
            (record("create", "../x"), b"edit 20"),
            (record("remove", "a", b"abcd"), b"range 0"),
            (record("rename", "a", b"abcde", dest="empty"), b"occupied 0"),
            (record("splice", "a", b"", b"x", 6), b"range 0"),
            (b"splice a 01 0 1\nx", b"number 20"),
        ]
        for payload, expected in cases:
            self.expect(header + payload, b"error " + expected + b"\n")
        assert before == walk(self.store)
        changes = [(4, b"e", b""), (1, b"bc", b"XYZ")]
        for pos, old, new in changes:
            batch += record("splice", "a", old, new, pos)
        self.expect(batch, b"written 1\n")
        self.expect(b"export 0\n", archive(tree))
        tree["new/x"] = b"\x00\n"
        del tree["empty"]
        tree["moved"] = tree.pop("nested/copy")
        tree["a"] = splices(tree["a"], changes)
        self.expect(b"export 1\n", archive(tree))
        self.expect(b"tip main\n", b"tip 1\n")

    def diverge(self):
        model = Oracle(self)
        model.fork("f1", "side")
        model.fork("f2", "clash")
        base = model.trees[0]
        changes = [(4, b"e", b"X"), (0, b"a", b"first")]
        patch = b"".join(record("splice", "a", old, new, pos)
                         for pos, old, new in changes)
        patch += record("rename", "nested/copy", b"abcde", dest="moved")
        patch += record("remove", "empty") + record("create", "created", new=b"hello")
        main = {"a": splices(base["a"], changes), "moved": b"abcde", "created": b"hello"}
        model.change("m", "main", main, patch)
        extra = {"local": b"keep\nthis\nline"}
        model.change("s", "side", base | extra, record("create", "local", new=extra["local"]))
        model.change("p", "side", main | extra, operation="pick", source=1)
        model.change("r", "side", base | extra, operation="revert", source=3)
        model.change("c", "clash", base | {"a": b"abcd!"},
                     record("splice", "a", b"e", b"!", 4))
        return model

    def stage3(self):
        model = self.diverge()
        before = walk(self.store)
        self.expect(b"pick clash 5 fail 1\n", b"error preimage 0\n")
        self.expect(b"pick main 1 root 0\n", b"error root 0\n")
        self.expect(b"fork side 4 again main\n", b"error branch-name 0\n")
        assert before == walk(self.store)
        self.expect(b"log side moved\n", b"4 3 revert 3\n3 2 pick 1\n")
        self.expect(b"log main nested/copy\n", b"1 0 commit 0\n")
        self.expect(b"log side local\n", b"2 0 commit 0\n")
        self.expect(b"log main local\n", b"")
        reverse = record("rename", "moved", b"abcde", dest="nested/copy")
        reverse += record("create", "empty") + record("remove", "created", b"hello")
        reverse += record("splice", "a", b"first", b"a", 0)
        reverse += record("splice", "a", b"X", b"e", 8)
        self.expect(b"inverse 3\n", reverse)
        self.expect(b"patch 4\n", reverse)
        self.expect(b"diff 2 4\n", b"")
        self.expect(b"diff 0 1\n",
                    record("splice", "a", b"abcde", b"firstbcdX")
                    + record("remove", "empty") + record("remove", "nested/copy", b"abcde")
                    + record("create", "created", new=b"hello")
                    + record("create", "moved", new=b"abcde"))
        edits = record("splice", "local", b"this", b"another", 5)
        edits += record("splice", "a", b"b", b"", 1) + record("splice", "a", b"c", b"", 2)
        model.change("d", "side", model.trees[4] | {"a": b"ade", "local": b"keep\nanother\nline"}, edits)
        self.expect(b"diff 4 6\n", record("splice", "a", b"abcde", b"ade")
                    + record("splice", "local", b"this\n", b"another\n", 5))
        self.expect(b"inverse 6\n", record("splice", "a", b"", b"bc", 1)
                    + record("splice", "local", b"another", b"this", 5))
        model.change("undo", "side", model.trees[4], operation="revert", source=6)
        model.verify()

    def rejected_bundle(self, data, expected):
        self.reset()
        answer = self.run(b"import\n" + data)
        assert answer.startswith(b"error " + expected + b" "), (expected, answer)
        assert walk(self.store) == {"lock": b""}
        self.count += 1
        self.expect(b"verify\n", b"error missing 0\n")

    def interrupted(self, model):
        # Both complete files and an abandoned stage. No crash is required.
        committed = self.store / "history"
        staged = self.store / "next"
        old = model.storage()["history"]
        staged.write_bytes(old[:47])
        self.expect(b"snapshots\n", model.snapshots())
        assert committed.read_bytes() == old and staged.read_bytes() == old[:47]
        patch = record("create", "later", new=b"more")
        new_tree = model.trees[4] | {"later": b"more"}
        command = b"commit side 4 late\n" + patch
        reverse = record("remove", "later", b"more")
        preview = f"written 6\npatch {len(patch)}\n".encode() + patch
        preview += f"inverse {len(reverse)}\n".encode() + reverse + archive(new_tree)
        self.expect(b"preview\n" + command, preview)
        assert committed.read_bytes() == old and staged.read_bytes() == old[:47]
        model.change("late", "side", new_tree, patch)
        assert not staged.exists()
        new = model.storage()["history"]
        assert committed.read_bytes() == new
        self.expect(b"snapshots\n", model.snapshots())
        staged.write_bytes(old)
        self.expect(b"snapshots\n", model.snapshots())
        staged.unlink()
        committed.write_bytes(new[:-1])
        self.expect(b"verify\n", f"error references {new.index(model.heads())}\n".encode())
        assert committed.read_bytes() == new[:-1]

    def line_diff(self):
        self.reset()
        old = b"one\nkeep\nlast"
        (self.source / "f").write_bytes(old)
        self.expect(b"init\n", b"written 0\n")
        self.expect(b"fork main 0 branch work\n", b"forked work 0\n")
        new = b"two\nkeep\nend\n"
        self.expect(b"commit main 0 whole\n" + record("splice", "f", old, new), b"written 1\n")
        split = record("splice", "f", b"one\n", b"two\n")
        split += record("splice", "f", b"last", b"end\n", 9)
        self.expect(b"diff 0 1\n", split)
        self.expect(b"commit work 0 local\n" + record("splice", "f", b"keep", b"KEEP", 4),
                    b"written 2\n")
        self.expect(b"pick work 2 broad 1\n", b"error preimage 0\n")
        self.expect(b"commit work 2 narrow\n" + split, b"written 3\n")
        self.expect(b"export 3\n", archive({"f": b"two\nKEEP\nend\n"}))
        self.expect(b"diff 1 3\n", record("splice", "f", b"keep\n", b"KEEP\n", 4))
        # Exceed the LCS budget while keeping common end lines.
        self.reset()
        before, after = b"x\n" * 200, b"y\n" * 200
        (self.source / "f").write_bytes(b"A\n" + before + b"Z")
        self.expect(b"init\n", b"written 0\n")
        patch = record("splice", "f", before, after, 2)
        self.expect(b"commit main 0 lines\n" + patch, b"written 1\n")
        self.expect(b"diff 0 1\n", patch)

    def stage4(self):
        self.line_diff()
        model = self.diverge()
        data = model.bundle()
        self.expect(b"bundle\n", data)
        self.expect(b"branches\n", model.heads())
        self.expect(b"since side main\n", b"base 0\n" + b"".join(model.descriptions[2:5]))
        self.expect(b"since side side\n", b"base 4\n")
        self.expect(b"verify\n", model.summary())
        self.expect(b"snapshots\n", model.snapshots())
        self.expect(b"import\n" + data, b"error exists 0\n")
        request, reply = model.actions["p"]
        self.expect(request, reply)
        self.expect(b"receipt p\n", f"action {len(request)}\n".encode() + request + reply)
        self.expect(b"pick side 2 p 2\n", b"error action-conflict 0\n")
        self.expect(b"pick side 2 fresh 1\n", b"error stale 4\n")
        assert walk(self.store) == model.storage()
        self.interrupted(model)
        data = model.bundle()
        for before, after, code in [
                (b"1 0 commit 0", b"1 9 commit 0", b"parent"),
                (b"3 2 pick 1", b"3 2 pick 5", b"provenance"),
                (b"firstbcdX", b"firstbcdY", b"result"),
                (b"written 1\n", b"written 8\n", b"reply"),
                (b"fork main 0 f2", b"fork main 0 f1", b"action-conflict"),
                (b"main 1\nside", b"main 4\nside", b"manifest"),
                (b"firsta", b"firstz", b"restoration"),
                (b"commit side 4", b"commit side 9", b"stale")]:
            assert before in data, before
            self.rejected_bundle(data.replace(before, after, 1), code)
        self.rejected_bundle(data[:-1], b"short")
        self.rejected_bundle(data + b"X", b"tail")
        self.rejected_bundle(data[:data.index(b"firstbcdX") + 2], b"short")
        self.rejected_bundle(data.replace(b"stack 1 ", b"stack 2 ", 1), b"version")
        self.reset()
        self.expect(b"import\n" + data, model.summary())
        self.expect(b"bundle\n", data)
        self.expect(b"snapshots\n", model.snapshots())
        model.verify()
        for request, reply in model.actions.values():
            self.expect(request, reply)
        assert walk(self.store) == model.storage()
        self.reset()
        full, expected = boundary_bundle()
        self.expect(b"import\n" + full, b"verified 64 8 70\n")
        self.expect(b"snapshots\n", expected)
        self.expect(b"fork main 63 ninth extra\n", b"error branches 8\n")
        self.expect(b"tip main\n", b"tip 63\n")
        self.expect(b"bundle\n", full)
        assert len(list(self.store.glob("blob-*"))) == 64


    def stage5(self):
        model = Oracle(self)
        lock = self.store / "lock"
        inode = lock.stat().st_ino
        candidates = {
            key: f"commit main 0 {key}\n".encode() + record("create", key, new=key.encode())
            for key in ("red", "blue")
        }
        before = walk(self.store)
        with lock.open("rb") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            self.expect(candidates["red"], b"error busy 0\n")
            self.expect(b"tip main\n", b"error busy 0\n")
        assert before == walk(self.store)
        with ThreadPoolExecutor(2) as pool:
            answers = dict(zip(candidates, pool.map(self.once, candidates.values())))
        for key, answer in answers.items():
            if answer == b"error busy 0\n":
                answers[key] = self.once(candidates[key])
        assert sorted(answers.values()) == [b"error stale 1\n", b"written 1\n"], answers
        self.count += 2
        key = next(k for k, v in answers.items() if v == b"written 1\n")
        model.actions[key] = candidates[key], answers[key]
        model.trees.append(model.trees[0] | {key: key.encode()})
        model.parents.append(0)
        model.descriptions.append(b"1 0 commit 0\n")
        model.branches["main"] = 1
        model.change("later", "main", model.trees[1] | {"other": b""}, record("create", "other"))
        model.verify()
        before = walk(self.store)
        self.expect(candidates[key], answers[key])
        self.expect(b"bundle\n", model.bundle())
        assert before == walk(self.store) and inode == lock.stat().st_ino


    def stage6(self):
        import recovery
        original = self.ir
        probe = recovery.instrument(HERE, self.root / "cuts", emit)
        patch = record("splice", "a", b"bc", b"Q", 1)
        request = b"commit main 0 once\n" + patch
        for name in [*recovery.BARRIERS, "failure"]:
            model = Oracle(self)
            old = model.bundle()
            model.actions["once"] = request, b"written 1\n"
            model.trees.append(model.trees[0] | {"a": b"aQde"})
            model.parents.append(0)
            model.descriptions.append(b"1 0 commit 0\n")
            model.branches["main"] = 1
            self.ir = probe
            if name == "failure":
                marker = self.store / name
                marker.touch()
                assert self.once(request) == b"error uncertain 5\n"
                marker.unlink()
            else:
                recovery.interrupt(self, name, request)
            self.ir = original
            early = name in ("created", "written", "synced")
            self.expect(b"bundle\n", old if early else model.bundle())
            self.expect(request, b"written 1\n")
            before = walk(self.store)
            assert "next" not in before
            self.expect(request, b"written 1\n")
            self.expect(b"inverse 1\n", record("splice", "a", b"Q", b"bc", 1))
            self.expect(b"bundle\n", model.bundle())
            self.expect(b"snapshots\n", model.snapshots())
            assert before == walk(self.store)
        # A real error before rename leaves no receipt.
        self.fixture()
        (self.store / "next").mkdir()
        before = walk(self.store)
        self.expect(request, b"error cleanup 21\n")
        assert before == walk(self.store) and (self.store / "next").is_dir()
        self.expect(b"receipt once\n", b"error action 0\n")


    def stage7(self):
        refusal = subprocess.run([COMPILER, "check", HERE / "controls/conflict.vva"],
                                 timeout=90, capture_output=True)
        assert refusal.returncode and b":10:17: E_OBLIGATION cannot drop tx" in refusal.stderr
        subprocess.run([COMPILER, "run", HERE / "controls/settled.vva", "--engine", self.engine],
                       timeout=90, check=True)
        self.count += 2
        model = self.diverge()
        expected = model.storage()
        assert walk(self.store) == expected
        live = len(expected) - 2
        # A collision of 251 * 1 + 0 with 251 * 0 + 251.
        a, b = b"\x01\x00", b"\x00\xfb"
        assert blob(live, a) == blob(live, b)
        occupied = self.store / blob(live, b)
        occupied.write_bytes(b)
        before = walk(self.store)
        edits = record("create", "a1", new=a) + record("create", "a2", new=b)
        self.expect(b"commit main 1 bodies\n" + edits, f"error collision {live}\n".encode())
        assert walk(self.store) == before
        (self.store / "object-next").write_bytes(b"partial")
        self.expect(b"gc\n", f"objects {live} removed 2\n".encode())
        assert walk(self.store) == expected
        model.change("bodies", "main", model.trees[1] | {"a1": a, "a2": b}, edits)
        self.expect(b"bundle\n", model.bundle())
        assert walk(self.store) == model.storage()
        bad = self.store / blob(0, b"abcde")
        bad.write_bytes(b"abcdf")
        damaged = walk(self.store)
        self.expect(b"gc\n", b"error identity 0\n")
        self.expect(b"verify\n", b"error identity 0\n")
        assert walk(self.store) == damaged
        bad.write_bytes(b"abcde")
        model.verify()

        # A cold independent import. Two long-lived equal bodies occupy one slot.
        model = Oracle(self)
        model.trees = [{"shared": b"x" * 256, "other": b"x" * 256, "v": bytes([0])}]
        for i in range(1, 80):
            key = f"s{i}"
            patch = record("splice", "v", bytes([i - 1]), bytes([i]))
            request = f"commit main {i - 1} {key}\n".encode() + patch
            model.actions[key] = request, f"written {i}\n".encode()
            model.trees.append(model.trees[0] | {"v": bytes([i])})
            model.descriptions.append(f"{i} {i - 1} commit 0\n".encode())
            model.parents.append(i - 1)
            model.branches["main"] = i
        for i in range(7):
            key = f"f{i}"
            model.actions[key] = f"fork main 79 {key} b{i}\n".encode(), f"forked b{i} 79\n".encode()
            model.branches[f"b{i}"] = 79
        self.reset()
        data = model.bundle()
        self.expect(b"import\n" + data, model.summary())
        saved = model.storage()
        assert walk(self.store) == saved
        assert sum(map(len, saved.values())) < 16000
        self.expect(b"snapshots\n", model.snapshots())
        self.expect(b"commit main 79 last\ncreate z 0\n", b"error revisions 80\n")
        self.expect(b"bundle\n", data)
        assert walk(self.store) == saved


    def stage8(self):
        from git_fixture import git
        base = self.root / "git"
        base.mkdir()
        old = b"first\n" + b"".join(f"{i}\n".encode() for i in range(15)) + b"last"
        new = b"HEAD\nnew\n" + b"".join(f"{i}\n".encode() for i in range(14)) + b"END"
        for name, body in [("a", old), ("b", new)]:
            (base / name).mkdir()
            (base / name / "f").write_bytes(body)
        patch = git(base, "diff", "--no-index", "--no-prefix", "--no-renames",
                    "--no-ext-diff", "--no-textconv", "a/f", "b/f", status=1)
        assert patch.count(b"\n@@ ") == 2 and b"\\ No newline" in patch
        model = Oracle(self, {"f": old})
        before = walk(self.store)
        header = b"apply main 0 text\n"
        for wrong, code in [
                (patch.replace(b"-last\n", b"-lost\n"), b"context"),
                (patch.replace(b" 1\n", b" X\n"), b"context"),
                (patch.replace(b"@@ -1,", b"@@ -2,"), b"coordinate"),
                (patch.replace(b"100644", b"100755"), b"metadata"),
                (patch.replace(b"b/f", b"b/../f"), b"path"),
                (patch.replace(b"+++ b/f", b"+++ b/g"), b"metadata"),
                (patch + patch, b"line"), (patch + b"\0", b"binary")]:
            assert wrong != patch
            actual = self.run(header + wrong)
            assert actual.startswith(b"error " + code + b" "), (actual, code)
            assert walk(self.store) == before
            self.count += 1
        model.derived("text", "main", header + patch, {"f": new}, record("splice", "f", old, new))
        model.reopened()
        self.expect(b"export 1\n", archive({"f": new}))
        self.expect(b"inverse 1\n", record("splice", "f", new, old))
        self.expect(header + patch, b"written 1\n")
        for width in (1, 2):
            self.close()
            self.width = width
            diff = self.run(b"unified 0 1 f\n")
            clean = base / f"work{width}"
            clean.mkdir()
            (clean / "f").write_bytes(old)
            git(clean, "apply", "--check", "-", data=diff)
            git(clean, "apply", "-", data=diff)
            assert walk(clean) == {"f": new}
            self.count += 2
            self.expect(b"export 1\n", archive(walk(clean)))
            self.expect(b"unified 1 1 f\n", b"")
        prefix = b"diff --git a/f b/f\n--- a/f\n+++ b/f\n"
        self.expect(b"apply main 1 add\n" + prefix + b"@@ -0,0 +1 @@\n+front\n", b"written 2\n")
        self.expect(b"show 2 f\n", b"front\n" + new)
        self.expect(b"apply main 2 del\n" + prefix + b"@@ -1 +0,0 @@\n-front\n", b"written 3\n")
        self.expect(b"show 3 f\n", new)
        self.reset()
        legacy = model.bundle()
        (self.store / "history").write_bytes(legacy)
        self.expect(b"bundle\n", legacy)
        model.fork("upgrade", "topic")
        model.reopened()
        self.expect(b"apply main 1 bad\n" + b"x" * (200001 - len(b"apply main 1 bad\n")),
                    b"error action-size 200001\n")


    def pair(self, base, left, right):
        model = Oracle(self, {"k": base})
        model.fork("branch", "side")
        for i, (name, body) in enumerate([("main", left), ("side", right)], 1):
            patch = (record("remove", "k", base) if body is None else
                     record("splice", "k", base, body))
            model.change(f"c{i}", name, {} if body is None else {"k": body}, patch)
        return model

    def absence(self, both):
        self.pair(b"A", None, None if both else b"")
        before = walk(self.store)
        reply = self.run(b"merge main 1 join side 2\n")
        heads = self.run(b"branches\n")
        observed = reply, heads, self.run(b"export " + heads.split()[3] + b"\n")
        expected = ((b"written 3\n", b"heads 2\nmain 3\nside 2\n", archive({})) if both else
                    (b"conflicts 0 1\nk\nabsent\nfile 0\n", b"heads 2\nmain 1\nside 2\n", archive({})))
        print(self.engine, "delete/delete" if both else "delete/empty", observed,
              "oracle", observed == expected, flush=True)
        if observed != expected:
            raise AssertionError(observed)
        self.count += 3
        if not both:
            assert before == walk(self.store)

    def stage9(self):
        from git_fixture import git
        self.absence(True)
        self.absence(False)
        self.expect(b"resolve main 1 answer side 2\nk theirs\n", b"written 3\n")
        self.expect(b"export 3\n", archive({"k": b""}))
        self.expect(b"inverse 3\n", record("remove", "k"))
        self.expect(b"revert main 3 undo 3\n", b"written 4\n")
        self.expect(b"export 4\n", archive({}))
        self.expect(b"log main\n", b"4 3 revert 3\n3 1 resolve 2\n1 0 commit 0\n0 0 init 0\n")
        clean = self.root / "merge-file"
        clean.mkdir()
        base = b"first\nkeep\nlast\n"
        left = b"FIRST\nkeep\nlast\n"
        for right in (b"first\nkeep\nLAST\n", left):
            model = self.pair(base, left, right)
            for name, body in [("ours", left), ("base", base), ("theirs", right)]:
                (clean / name).write_bytes(body)
            expected = git(clean, "merge-file", "-p", "ours", "base", "theirs")
            patch = b"" if right == left else record("splice", "k", b"last\n", b"LAST\n", 11)
            model.derived("join", "main", b"merge main 1 join side 2\n", {"k": expected}, patch, 2)
            model.reopened()
            self.expect(b"export 3\n", archive({"k": expected}))
            self.expect(b"merge main 1 join side 2\n", b"written 3\n")
            self.expect(b"log main\n", b"3 1 merge 2\n1 0 commit 0\n0 0 init 0\n")
            data = self.run(b"bundle\n")
            self.reset()
            self.expect(b"import\n" + data, b"verified 4 2 4\n")
            self.expect(b"export 3\n", archive({"k": expected}))
            self.expect(b"revert main 3 undo 3\n", b"written 4\n")
            self.expect(b"export 4\n", archive({"k": left}))
        self.pair(b"A", b"B", b"C")
        self.expect(b"merge main 1 m side 2\n", b"conflicts 0 1\nk\nfile 1\nBfile 1\nC")
        self.expect(b"commit side 2 later\ncreate t 0\n", b"written 3\n")
        before = walk(self.store)
        self.expect(b"resolve main 1 r side 2\nk ours\n", b"error stale-source 3\n")
        self.expect(b"resolve main 0 r side 3\nk ours\n", b"error stale 1\n")
        assert walk(self.store) == before
        self.expect(b"resolve main 1 r side 3\nk theirs\n", b"written 4\n")
        self.expect(b"export 4\n", archive({"k": b"C", "t": b""}))
        # Side's last tip is now an ancestor even though it isn't a first parent.
        self.expect(b"commit side 3 follow\nsplice k 0 1 1\nCD", b"written 5\n")
        self.expect(b"merge main 4 again side 5\n", b"written 6\n")
        self.expect(b"export 6\n", archive({"k": b"D", "t": b""}))
        clone = self.root / "merge-mutant"
        clone.mkdir()
        for path in HERE.glob("*.vva"):
            shutil.copy(path, clone)
        source = clone / "merge.vva"
        text = source.read_text()
        marker = "(Some(one), None) | (None, Some(one)) => false"
        assert text.count(marker) == 1
        source.write_text(text.replace(marker, marker[:-5] + "one.data.is_empty()"))
        original = self.ir
        self.ir = emit(clone)
        self.absence(True)
        try:
            self.absence(False)
        except AssertionError as wrong:
            assert wrong.args == ((b"written 3\n", b"heads 2\nmain 3\nside 2\n", archive({})),), wrong
            self.count += 1
        else:
            raise AssertionError("absence mutation survived")
        self.ir = original


    def stage10(self):
        import peer
        program = peer.extract(self.root / "pinned")
        ir = emit(program)
        self.reset()
        files = {"empty": b"", "payload": b"error range 256 0\n",
                 "a/b/c/raw": bytes(range(256)) + b"\0", "old": b"rename"}
        for path, data in files.items():
            file = self.source / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(data)
        self.expect(b"init\n", b"written 0\n")
        self.expect(b"fork main 0 fork offline\n", b"forked offline 0\n")
        self.expect(b"commit offline 0 move\n" + record("rename", "old", files["old"], dest="new"),
                    b"written 1\n")
        files["new"] = files.pop("old")
        self.expect(b"export 1\n", archive(files))
        self.expect(b"commit offline 1 later\ncreate later 1\nx", b"written 2\n")
        self.expect(b"commit main 0 huge\n" + record("create", "huge", new=b"q" * 32768),
                    b"written 3\n")

        def materialize(dest, rev, expected):
            command = [COMPILER, "run", self.ir, "--entry", "materialize", "--engine", self.engine,
                       "--grant", f"store={self.store}", "--grant", f"dest={dest}",
                       "--grant", "input", "--grant", "out", "--grant", f"threads={self.width}"]
            actual = subprocess.run(command, input=f"materialize {rev}\n".encode(),
                                    check=True, timeout=120, stdout=subprocess.PIPE).stdout
            assert actual == expected, actual
            self.count += 1

        dest = self.root / "export"
        dest.mkdir()
        before = walk(self.store)
        materialize(dest, 3, b"error pages 130\n")
        assert not list(dest.iterdir())
        materialize(dest, 1, b"tree 4\n")
        assert walk(dest / "tree") == files
        materialize(dest, 1, b"error destination 0\n")
        comparison = peer.roundtrip(self, COMPILER, ir, dest / "tree", files)
        assert walk(comparison) == files and walk(self.store) == before
        self.expect(b"export 1\n", archive(walk(comparison)))
        # Audit the files extracted from the image under a fresh read grant.
        self.close()
        self.source = comparison
        self.expect(b"audit 1\n", b"audit 1 4 0 0 0\npatch 0\ninverse 0\n")
        self.close()
        assert walk(self.store) == before
        # Components are individually legal. The directory prefixes put
        # the second revision one entry over the peer's complete name table.
        at_limit = {f"d{i}/a/b/f": b"" for i in range(24)}
        model = Oracle(self, at_limit)
        model.change("extra", "main", at_limit | {"extra": b""}, record("create", "extra"))
        second = self.root / "many"
        second.mkdir()
        before = walk(self.store)
        materialize(second, 1, b"error entries 97\n")
        assert not list(second.iterdir())
        materialize(second, 0, b"tree 24\n")
        assert walk(second / "tree") == at_limit and walk(self.store) == before


    def stage11(self):
        model = Oracle(self)
        model.fork("branch", "review")
        base = model.bundle()
        model.change("first", "review", model.trees[0] | {"a": b"aQde"},
                     record("splice", "a", b"bc", b"Q", 1))
        model.change("second", "main", model.trees[1], operation="pick", source=1)
        end = model.bundle()
        delta = b"delta 1 1 2\n" + hashlib.sha256(base).digest()
        for key in ("first", "second"):
            request, reply = model.actions[key]
            delta += f"action {len(request)}\n".encode() + request + reply
        delta += hashlib.sha256(end).digest()
        for width in (1, 2):
            self.close()
            self.width = width
            self.expect(b"delta 1\n", delta)
        self.expect(b"delta 3\n", b"delta 1 3 0\n" + hashlib.sha256(end).digest() * 2)
        self.expect(b"delta 4\n", b"error base 4\n")
        self.reset()
        self.expect(b"import\n" + base.replace(b"branch review", b"branch Review").replace(
            b"forked review", b"forked Review").replace(b"review 0", b"Review 0"), b"verified 1 2 1\n")
        before = walk(self.store)
        self.expect(b"receive\n" + delta, b"error base 1\n")
        assert walk(self.store) == before
        self.reset()
        self.expect(b"import\n" + base, b"verified 1 2 1\n")
        before = walk(self.store)
        self.expect(b"receive\n" + delta[:-1] + bytes([delta[-1] ^ 1]), b"error target 2\n")
        self.expect(b"receive\n" + delta.replace(b"written 2", b"written 3"), b"error reply 1\n")
        assert walk(self.store) == before
        self.expect(b"receive\n" + delta, model.summary())
        self.expect(b"bundle\n", end)
        self.expect(b"receive\n" + delta, b"error base 3\n")
        self.expect(b"snapshots\n", model.snapshots())
        assert walk(self.store) == model.storage()


    def stage12(self):
        model = Oracle(self, {"a": b"0", "b": b"0"})
        model.fork("f", "topic")
        for name, char, rev in [("main", b"1", 1), ("topic", b"2", 2)]:
            edits = b"".join(record("splice", path, b"0", char) for path in ("a", "b"))
            model.change(f"c{rev}", name, {"a": char, "b": char}, edits)
        report = b"conflicts 0 2\na\nfile 1\n1file 1\n2b\nfile 1\n1file 1\n2"
        request = b"resolve main 1 review topic 2\n"
        choices = b"a theirs\nb ours\n"
        def progress(done):
            return f"decisions {done} 2\n".encode() + request + b"".join(
                choices.splitlines(keepends=True)[:done]) + report
        self.expect(b"begin main 1 review topic 2\n", progress(0))
        before = walk(self.store)
        self.expect(b"choose review b ours\n", b"error decision 0\n")
        self.expect(b"choose review a both\n", b"error choice 0\n")
        self.expect(b"resume wrong\n", b"error review-id 0\n")
        self.expect(b"begin main 1 new topic 2\n", b"error pending 0\n")
        assert before == walk(self.store)
        self.expect(b"choose review a theirs\n", progress(1))
        self.close()
        review = self.store / "review"
        def image(prefix):
            return f"review 2 {len(prefix)}\n".encode() + prefix + report
        saved = image(request + b"a theirs\n")
        assert review.read_bytes() == saved
        review.write_bytes(image(request + b"b theirs\n"))
        self.expect(b"resume review\n", b"error decision 0\n")
        review.write_bytes(saved)
        (self.store / "review-next").write_bytes(b"partial")
        self.expect(b"resume review\n", progress(1))
        before = walk(self.store)
        self.expect(b"choose review a theirs\n", progress(1))
        self.expect(b"choose review a ours\n", b"error decided 0\n")
        self.expect(b"finish review\n", b"error incomplete 1\n")
        assert before == walk(self.store)
        self.expect(b"choose review b ours\n", progress(2))
        self.close()
        assert not (self.store / "review-next").exists()
        assert review.read_bytes() == image(request + choices)
        self.expect(b"resume review\n", progress(2))
        self.expect(b"finish review\n", b"written 3\n")
        self.close()
        self.expect(b"finish review\n", b"written 3\n")
        self.expect(b"export 3\n", archive({"a": b"2", "b": b"1"}))
        self.expect(b"discard review\n", b"discarded\n")
        self.expect(b"resume review\n", b"error no-review 0\n")
        model.derived("review", "main", request + choices, {"a": b"2", "b": b"1"},
                      record("splice", "a", b"1", b"2"), 2)
        model.reopened()
        self.expect(b"verify\n", model.summary())
        self.pair(b"A", b"B", b"C")
        self.expect(b"begin main 1 other side 2\n",
                    b"decisions 0 1\nresolve main 1 other side 2\nconflicts 0 1\nk\nfile 1\nBfile 1\nC")
        self.expect(b"commit side 2 extra\ncreate t 0\n", b"written 3\n")
        before = walk(self.store)
        self.expect(b"choose other k ours\n", b"error stale-source 3\n")
        assert before == walk(self.store)
        self.expect(b"discard other\n", b"discarded\n")


    def stage13(self):
        old = {"a": b"", "b": b"same\nlast", "k/q": b"error range 256 0\n",
               "r": b"\x80\x00", "z": b"gone"}
        model = Oracle(self, old)
        clean = b"audit 0 5 0 0 0\npatch 0\ninverse 0\n"
        self.expect(b"audit 0\n", clean)
        frozen = walk(self.store)
        current = {"b": b"same\nlast\n", "c": b"", "k/q": old["k/q"],
                   "r": b"\x80\xff", "zz": b""}
        for name in old.keys() - current.keys():
            (self.source / name).unlink()
        for name, data in current.items():
            (self.source / name).write_bytes(data)
        forward = (record("remove", "a") + record("splice", "b", b"last", b"last\n", 5)
                   + record("splice", "r", old["r"], current["r"])
                   + record("remove", "z", b"gone") + record("create", "c")
                   + record("create", "zz"))
        back = reverse_patch(old, current, forward)
        report = (b"audit 0 1 2 2 2\nmissing a 0\nchanged b 9 10 9\nextra c 0\n"
                  b"changed r 2 2 1\nmissing z 4\nextra zz 0\n"
                  + f"patch {len(forward)}\n".encode() + forward
                  + f"inverse {len(back)}\n".encode() + back)
        self.expect(b"audit 0\n", report)
        (self.source / "invalid name").touch()
        self.expect(b"audit 0\n", b"error path 1\n")
        (self.source / "invalid name").unlink()
        assert walk(self.store) == frozen
        model.change("accept", "main", current, forward)
        self.expect(b"audit 1\n", clean.replace(b"audit 0", b"audit 1"))
        self.expect(b"audit 0\n", report)
        self.expect(b"inverse 1\n", back)
        before = walk(self.store)
        self.expect(b"commit main 0 stale\n" + forward, b"error stale 1\n")
        assert before == walk(self.store) and walk(self.source) == current
        model.change("restore", "main", old, back)
        model.reopened()
        # A reference cannot skip the first-use ordinal or name a missing slot.
        index = self.store / "history"
        image = index.read_bytes()
        for invalid in (b"a 1\n", b"a 7\n"):
            damaged = image.replace(b"a 0\n", invalid, 1)
            assert damaged != image
            index.write_bytes(damaged)
            frozen = walk(self.store)
            self.expect(b"gc\n", b"error reference " + invalid[2:])
            assert frozen == walk(self.store)
        index.write_bytes(image)
        self.expect(b"bundle\n", model.bundle())
        self.rejected_bundle(b"stack 1 87\n", b"number")


    def stage14(self):
        import recovery
        import time
        old = b"\x01\x00"
        model = Oracle(self, {"f": old})
        model.fork("split", "side")
        model.change("edit", "main", {"f": b"now"}, record("splice", "f", old, b"now"))
        model.change("also", "side", {"f": b"copy"}, record("splice", "f", old, b"copy"))
        self.expect(b"index\n", b"indexed 3\n")
        path = self.store / "index"
        saved = path.read_bytes()
        refs = model.storage()["history"]
        offsets = [refs.index(f"tree 1\nf {i}\n".encode()) for i in range(3)]
        table = b"index 1 3\n" + b"".join(f"{i}\n".encode() for i in offsets)
        hashes = b"".join(hashlib.sha256(x).digest() for x in (refs, old, b"now", b"copy"))
        assert saved == table + hashlib.sha256(hashes + table).digest()
        self.close()
        for verb in ("export", "indexed"):
            started = time.monotonic_ns()
            actual = self.once(f"{verb} 2\n".encode())
            elapsed = time.monotonic_ns() - started
            assert actual == archive(model.trees[2]), actual
            print(self.engine, "cold", verb, "revisions=3 elapsed_ns", elapsed, flush=True)
            self.count += 1
        for i, files in enumerate(model.trees):
            self.expect(f"indexed {i}\n".encode(), archive(files))
        self.expect(b"indexed 3\n", b"error index-revision 3\n")
        path.write_bytes(saved[:-1] + bytes([saved[-1] ^ 1]))
        self.expect(b"indexed 1\n", b"error stale-index 0\n")
        self.expect(b"verify\n", model.summary())
        path.write_bytes(saved)
        historical = self.store / blob(0, old)
        historical.write_bytes(b"\x00\xfb")  # Same rolling checksum.
        self.expect(b"indexed 2\n", b"error stale-index 0\n")
        self.close()
        self.expect(b"export 2\n", b"error preimage 0\n")
        historical.write_bytes(old)
        self.expect(b"indexed 2\n", archive({"f": b"copy"}))
        self.close()
        original = self.ir
        cuts = self.root / "cuts"
        self.ir = emit(cuts) if cuts.exists() else recovery.instrument(HERE, cuts, emit)
        request = b"commit main 1 next\ncreate new 0\n"
        recovery.interrupt(self, "durable", request)
        self.ir = original
        self.expect(b"indexed 1\n", b"error stale-index 0\n")
        self.expect(request, b"written 3\n")
        self.expect(b"export 3\n", archive({"f": b"now", "new": b""}))
        self.expect(b"index\n", b"indexed 4\n")
        self.expect(b"indexed 3\n", archive({"f": b"now", "new": b""}))


    def stage15(self):
        unchanged = b"audit 0 1 0 0 0\npatch 0\ninverse 0\n"
        drop = record("remove", "k")
        restore = record("create", "k")
        missing = (b"audit 0 0 1 0 0\nmissing k 0\n"
                   + f"patch {len(drop)}\n".encode() + drop
                   + f"inverse {len(restore)}\n".encode() + restore)

        def audit():
            model = Oracle(self, {"k": b"", "other": b"original"})
            (self.source / "other").write_bytes(b"dirty")
            before = walk(self.store)
            self.expect(b"audit main 0 k\n", unchanged)
            (self.source / "k").unlink()
            actual = self.run(b"audit main 0 k\n")
            assert before == walk(self.store) and walk(self.source) == {"other": b"dirty"}
            print(self.engine, "absent empty", actual, "oracle", actual == missing, flush=True)
            if actual != missing:
                raise AssertionError(actual)
            self.count += 1
            return model

        model = audit()
        model.change("take", "main", {"other": b"original"}, drop)
        self.expect(b"inverse 1\n", restore)
        before = walk(self.store)
        self.expect(b"audit main 0 k\n", b"error stale 1\n")
        self.expect(b"commit main 0 old\n" + drop, b"error stale 1\n")
        self.expect(b"audit main 1 ../k\n", b"error path 0\n")
        self.expect(b"audit main 1 k\n", b"audit 1 0 0 0 0\npatch 0\ninverse 0\n")
        assert before == walk(self.store)
        model.change("restore", "main", model.trees[0], restore)
        model.reopened()
        clone = self.root / "audit-mutant"
        clone.mkdir()
        for path in HERE.glob("*.vva"):
            shutil.copy(path, clone)
        target = clone / "audit.vva"
        anchor = "None => Vec::new(),\n    };\n    review(id, &expected"
        text = target.read_text()
        assert text.count(anchor) == 1
        target.write_text(text.replace(anchor, anchor.replace("Vec::new()",
                          "vec![crate::objects::entry(name.to_string(), Vec::new())]")))
        original = self.ir
        self.ir = emit(clone)
        try:
            audit()
        except AssertionError as mismatch:
            assert mismatch.args == (unchanged,), mismatch
            self.count += 1
        else:
            raise AssertionError("missing path mutation survived")
        finally:
            self.ir = original


    def stage16(self):
        old = {"a": b"a\nkeep\nb", "empty": b"", "stay": b"unchanged"}
        new = {"a": b"x\nkeep\ny", "extra": b"\x00", "stay": b"unchanged"}
        remote = Oracle(self, new)
        data = remote.bundle()
        model = Oracle(self, old)
        (self.source / "a").write_bytes(new["a"])
        (self.source / "empty").unlink()
        (self.source / "extra").write_bytes(new["extra"])
        before = walk(self.store)
        picked = old | {"a": new["a"], "extra": new["extra"]}
        patch = (record("splice", "a", b"a\n", b"x\n")
                 + record("splice", "a", b"b", b"y", 7)
                 + record("create", "extra", new=b"\x00"))
        back = reverse_patch(old, picked, patch)
        rest = record("remove", "empty")
        result = (f"patch {len(patch)}\n".encode() + patch
                  + f"inverse {len(back)}\n".encode() + back
                  + f"remainder {len(rest)}\n".encode() + rest + archive(picked))
        self.expect(b"stage 0 2 directory\nextra\na\n", result)
        self.expect(b"stage 0 2 bundle 0\na\nextra\n" + data, result)
        self.expect(b"stage 0 2 directory\na\na\n", b"error selection 1\n")
        self.expect(b"stage 0 1 directory\nstay\n", b"error unchanged 0\n")
        self.expect(b"stage 0 1 bundle 0\na\n" + data + b"!", f"error tail {len(data)}\n".encode())
        assert walk(self.store) == before and walk(self.source) == new
        model.change("chosen", "main", picked, patch)
        self.expect(b"inverse 1\n", back)
        self.expect(b"export 1\n", archive(picked))
        model.change("rest", "main", new, rest)
        model.reopened()
        model = Oracle(self, {"k": b""})
        (self.source / "k").unlink()
        (self.source / "k").mkdir()
        (self.source / "k/x").touch()
        self.expect(b"stage 0 1 directory\nk/x\n", b"error collision 1\n")
        assert walk(self.store) == model.storage()


    def stage17(self):
        from git_fixture import git
        repo = self.root / "dag"
        repo.mkdir()
        git(repo, "init", "-q")
        empty = git(repo, "mktree").strip().decode()
        parents = [(), (0,), (0,), (1, 2), (2, 1), (3,)]
        commits = []
        closure = []
        for i, edges in enumerate(parents):
            args = [arg for parent in edges for arg in ("-p", commits[parent])]
            oid = git(repo, "-c", "user.name=fixture", "-c", "user.email=test@example.invalid",
                      "commit-tree", empty, *args, "-m", str(i)).decode().strip()
            commits.append(oid)
            closure.append({i}.union(*(closure[p] for p in edges)))

        model = Oracle(self, {})
        model.fork("f", "side")
        model.change("a", "main", {"a": b""}, record("create", "a"))
        model.change("b", "side", {"b": b""}, record("create", "b"))
        model.fork("pin", "saved")
        both = {"a": b"", "b": b""}
        model.derived("l", "main", b"merge main 1 l side 2\n", both, record("create", "b"), 2)
        model.derived("r", "side", b"merge side 2 r saved 1\n", both, record("create", "a"), 1)
        model.change("more", "main", both | {"c": b""}, record("create", "c"))
        model.reopened()
        for a in range(len(parents)):
            for b in range(a + 1):
                shared = closure[a] & closure[b]
                best = sorted(x for x in shared if not any(x in closure[y] for y in shared - {x}))
                answer = git(repo, "merge-base", "--all", commits[a], commits[b]).decode()
                assert best == sorted(commits.index(oid) for oid in answer.splitlines())
                result = f"bases {len(best)}\n" + "".join(f"{i}\n" for i in best)
                self.expect(f"bases {a} {b}\n".encode(), result.encode())
        before = walk(self.store)
        self.expect(b"merge main 5 ambiguous side 4\n", b"error ambiguous 2\n")
        self.expect(b"begin side 4 choose main 5\n", b"error ambiguous 2\n")
        assert before == walk(self.store)


    def stage18(self):
        import recovery
        self.pair(b"0", b"1", b"2")
        header = b"resolve main 1 q side 2\n"
        candidates = b"conflicts 0 1\nk\nfile 1\n1file 1\n2"
        start = b"decisions 0 1\n" + header + candidates
        done = b"decisions 1 1\n" + header + b"k theirs\n" + candidates
        self.expect(b"begin main 1 q side 2\n", start)
        self.close()
        original = self.ir
        cuts = self.root / "cuts"
        self.ir = emit(cuts) if cuts.exists() else recovery.instrument(HERE, cuts, emit)
        recovery.interrupt(self, "local-cut", b"choose q k theirs\n")
        self.ir = original
        assert (self.store / "review-next").read_bytes().endswith(b"k theirs\n" + candidates)
        self.expect(b"resume q\n", start)
        self.expect(b"choose q k theirs\n", done)
        self.close()
        image = (self.store / "review").read_bytes()
        self.pair(b"0", b"1", b"3")
        (self.store / "review").write_bytes(image)
        before = walk(self.store)
        for command in (b"resume q", b"choose q k theirs", b"finish q"):
            self.expect(command + b"\n", b"error candidates 0\n")
        assert before == walk(self.store)
        self.expect(b"discard q\n", b"discarded\n")
        self.expect(b"begin main 1 q side 2\n", start[:-1] + b"3")
        self.expect(b"choose q k theirs\n", done[:-1] + b"3")
        self.close()
        self.expect(b"commit main 1 move\ncreate new 0\n", b"written 3\n")
        self.close()
        before = walk(self.store)
        self.expect(b"finish q\n", b"error stale 3\n")
        assert walk(self.store) == before
        self.expect(b"discard q\n", b"discarded\n")
        self.expect(b"begin main 3 q side 2\n", (start[:-1] + b"3").replace(b"main 1", b"main 3"))
        self.expect(b"finish q\n", b"error incomplete 0\n")


    def stage19(self):
        self.reset()
        before = walk(self.store)

        def compare(a, b):
            expected = []
            for path in sorted(set(a) | set(b)):
                if path not in a:
                    expected.append(record("create", path, new=b[path]))
                elif path not in b:
                    expected.append(record("remove", path, a[path]))
                elif a[path] != b[path]:
                    expected.append(record("splice", path, a[path], b[path]))
            request = archive(a) + archive(b)
            edits = b"".join(expected)
            reverse_patch(a, b, edits)
            self.expect(b"compare serial\n" + request, edits)
            for width in (1, 2):
                self.close()
                self.width = width
                self.expect(b"compare split\n" + request, edits)

        old = {f"f{i:02}": b"same" for i in range(32)}
        old["big"] = b"A" * (81921 - 32 * 4)
        new = old | {"f21": b"\x00", "x": b"same", "z": b""}
        del new["f02"]
        compare(old, new)
        compare({f"p{i}": b"" for i in range(64)}, {f"q{i}": b"" for i in range(64)})
        self.expect(b"compare split\ntree 65\n", b"error number 8\n")
        self.expect(b"compare split\ntree 1\nf 131073\n", b"error number 16\n")
        self.expect(b"compare split\n" + archive({"f": b"k" * 131072}) + archive({}),
                    record("remove", "f", b"k" * 131072))
        self.expect(b"compare split\n" + archive({}) + archive({"a": b"", "a/b": b""}),
                    b"error collision 1\n")
        assert walk(self.store) == before


    def stage20(self):
        def digest(data):
            return hashlib.sha256(data).digest()

        model = Oracle(self, {"k": b""})
        offer = b"offer 0\n" + digest(model.bundle())
        self.expect(b"offer\n", offer)
        payload = bytes(range(256)) * 4
        model.change("one", "main", {"k": b"", "new": payload},
                     record("create", "new", new=payload))
        request, reply = model.actions["one"]
        delta = (b"delta 1 0 1\n" + offer[-32:] + f"action {len(request)}\n".encode()
                 + request + reply + digest(model.bundle()))
        packets = []
        n = len(delta)
        for i in range(0, n, 512):
            prefix = (f"part 1 {i} {n}\n".encode() + offer[-32:] + digest(delta)
                      + delta[i:i + 512])
            packets.append(prefix + digest(prefix))
            self.expect(f"part {i}\n".encode() + offer, packets[-1])
        a, b, c = packets
        self.expect(b"part 1\n" + offer, b"error offset 1\n")
        bad = b"offer 0\n" + bytes(32)
        self.expect(b"part 0\n" + bad, b"error base 0\n")
        Oracle(self, {"k": b"x"})
        before = walk(self.store)
        self.expect(b"append\n" + a, b"error base 0\n")
        assert walk(self.store) == before

        Oracle(self, {"k": b""})
        initial = walk(self.store)
        self.expect(b"append\n" + b, b"error offset 0\n")
        self.expect(b"append\n" + a, f"offset 512 {n}\n".encode())
        self.close()
        saved = self.store / "parts"
        prefix = saved.read_bytes()
        saved.write_bytes(prefix[:-1] + bytes([prefix[-1] ^ 1]))
        self.expect(b"offset\n", b"error part-sum 0\n")
        saved.write_bytes(prefix)
        self.expect(b"offset\n", f"offset 512 {n}\n".encode())
        self.expect(b"append\n" + a, b"error offset 512\n")
        self.expect(b"append\n" + c, b"error offset 512\n")
        self.expect(b"append\n" + b[:-1] + bytes([b[-1] ^ 1]), b"error part-sum 0\n")
        self.expect(b"install\n", b"error incomplete 512\n")
        assert walk(self.store) == initial | {"parts": prefix}
        self.expect(b"append\n" + b, f"offset 1024 {n}\n".encode())
        self.close()
        wrong = c[:-33] + bytes([c[-33] ^ 1])
        self.expect(b"append\n" + wrong + digest(wrong), b"error part-target 0\n")
        self.expect(b"append\n" + c, f"offset {n} {n}\n".encode())
        self.close()
        assert (self.store / "history").read_bytes() == initial["history"]
        self.expect(b"install\n", model.summary())
        self.expect(b"install\n", b"error base 1\n")
        self.expect(b"clear-parts\n", b"cleared\n")
        model.reopened()


    def stage21(self):
        import recovery
        import threading

        def token(branch, tree):
            return hashlib.sha256(f"lease {branch} 0\n".encode() + archive(tree)).digest()

        def race(names):
            gate = threading.Barrier(2, timeout=15)
            def writer(key):
                gate.wait()
                return self.once(requests[key])
            with ThreadPoolExecutor(2) as workers:
                replies = list(workers.map(writer, names))
            for i, answer in enumerate(replies):
                if answer == b"error busy 0\n":
                    replies[i] = self.once(requests[names[i]])
            self.count += 2
            return replies

        root = {"k": b"base"}
        for scenario in ("same", "independent", "duplicate", "death"):
            model = Oracle(self, root)
            model.fork("branch", "side")
            requests = {}
            branches = {"a": "main", "b": "side" if scenario == "independent" else "main"}
            patches = {name: record("create", name) for name in branches}
            for key, branch in branches.items():
                proof = token(branch, root)
                self.expect(f"lease {branch}\n".encode(), b"lease 0\n" + proof)
                requests[key] = f"guarded {branch} 0 {key}\n".encode() + proof + patches[key]
            before = walk(self.store)
            self.expect(b"guarded main 0 x\n" + token("main", {"k": b"Base"}) + patches["a"],
                        b"error review-token 0\n")
            self.expect(b"guarded main 0 x\n" + token("side", root) + patches["a"],
                        b"error review-token 0\n")
            assert before == walk(self.store)
            self.close()
            if scenario == "death":
                cuts = self.root / "cuts"
                original = self.ir
                self.ir = emit(cuts) if cuts.exists() else recovery.instrument(HERE, cuts, emit)
                recovery.interrupt(self, "durable", requests["a"])
                self.ir = original
            keys = ["a", "a" if scenario == "duplicate" else "b"]
            results = race(keys)
            expected = (b"written 2\n" if scenario == "independent" else
                        b"written 1\n" if scenario == "duplicate" else b"error stale 1\n")
            assert sorted(results) == sorted([b"written 1\n", expected]), results
            if scenario == "death":
                assert results[0] == b"written 1\n"
            for key, reply in sorted(zip(keys, results), key=lambda pair: pair[1]):
                if reply.startswith(b"written") and key not in model.actions:
                    model.derived(key, branches[key], requests[key], root | {key: b""}, patches[key])
            model.reopened()
            model.verify()


    def stage22(self):
        import recovery
        import select
        model = Oracle(self, {"a": b"A"})
        model.fork("fork", "side")
        model.change("first", "main", {"a": b"B"}, record("splice", "a", b"A", b"B"))
        old = model.storage()
        old_bundle, old_snapshots = model.bundle(), model.snapshots()
        request = b"commit side 0 extra\ncreate q 1\nC"
        self.close()
        cmd = [COMPILER, "run", self.ir, "--engine", self.engine, "--entry", "pinned",
               "--grant", f"store={self.store}", "--grant", "input", "--grant", "out"]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              start_new_session=True) as pin:
            try:
                pin.stdin.write(struct.pack("<I", 6) + b"pin 1\n")
                pin.stdin.flush()
                assert select.select([pin.stdout], [], [], 120)[0]
                assert pin.stdout.readline() == b"pinned 1\n"
                model.change("extra", "side", {"a": b"A", "q": b"C"}, record("create", "q", new=b"C"))
                orphan = self.store / "blob-orphan"
                orphan.write_bytes(b"abandoned")
                self.expect(b"gc\n", b"objects 3 removed 1\n")
                assert not orphan.exists()
                out, _ = pin.communicate(timeout=60)
                undo = record("splice", "a", b"B", b"A")
                assert pin.returncode == 0 and out == (f"inverse {len(undo)}\n".encode()
                                                      + undo + archive(model.trees[1]))
                self.count += 2
            finally:
                if pin.poll() is None:
                    os.killpg(pin.pid, signal.SIGKILL)
                    pin.wait(timeout=10)
        new = model.storage()
        original = self.ir
        cuts = self.root / "cuts"
        probe = emit(cuts) if cuts.exists() else recovery.instrument(HERE, cuts, emit)

        def restore(image):
            self.close()
            self.reset()
            for name, data in image.items():
                (self.store / name).write_bytes(data)

        def reopen(advanced):
            self.ir = original
            self.close()
            self.expect(b"bundle\n", model.bundle() if advanced else old_bundle)
            self.expect(b"snapshots\n", model.snapshots() if advanced else old_snapshots)
            self.expect(b"inverse 1\n", undo)
            if advanced:
                self.expect(b"inverse 2\n", record("remove", "q", b"C"))

        # Real deaths leave the current filesystem visible to a new reader.
        for cut in ("blob-written", "blob-renamed", "renamed", "durable"):
            restore(old)
            self.ir = probe
            recovery.interrupt(self, cut, request)
            reopen(cut in ("renamed", "durable"))
        abandoned = {"blob-orphan": b"abandoned"}
        restore(new | abandoned)
        self.ir = probe
        recovery.interrupt(self, "gc-cut", b"gc\n")
        reopen(True)
        restore(new | abandoned | {"failure": b""})
        self.ir = probe
        assert self.once(b"gc\n") == b"error uncertain 5\n"
        self.count += 1
        reopen(True)

        # Model loss separately. File sync preserves bytes, directory sync
        # preserves names. A pending atomic rename can retain either root.
        blob_name = (new.keys() - old.keys()).pop()
        installed = old | {blob_name: new[blob_name]}
        outcomes = [
            old, old | {"object-next": b""}, old | {"object-next": b"C"},
            installed, installed | {"next": b""},
            installed | {"next": new["history"][:17]},
            installed | {"next": new["history"]}, new, new | abandoned,
        ]
        for image in outcomes:
            restore(image)
            advanced = image["history"] == new["history"]
            reopen(advanced)
            self.expect(b"gc\n", f"objects {3 if advanced else 2} removed "
                        f"{sum(k not in (new if advanced else old) and k != 'next' for k in image)}\n".encode())
            reopen(advanced)

    def stage23(self):
        from git_fixture import git
        source = {"a": b"before\n", "gone": b"x\nlast", "none": b"", "same": b"\0"}
        target = {"a": b"after", "dir/add": b"diff --git a/a b/a\nline\n", "empty": b"", "same": b"\0"}
        changes = {
            "a": record("splice", "a", source["a"], target["a"]),
            "gone": record("remove", "gone", source["gone"]),
            "none": record("remove", "none"),
            "dir/add": record("create", "dir/add", new=target["dir/add"]),
            "empty": record("create", "empty"),
        }
        model = Oracle(self, source)
        model.change("edit", "main", target, b"".join(changes.values()))
        self.expect(b"patchset 1 1\n", b"")
        diff = self.run(b"patchset 0 1\n")
        assert diff.count(b"new file mode 100644\n") == diff.count(b"deleted file mode 100644\n") == 2
        repo = self.root / "staged"
        repo.mkdir()
        git(repo, "init", "-q")
        for name, body in source.items():
            (repo / name).write_bytes(body)
        git(repo, "add", "-A")
        tree = git(repo, "write-tree").strip().decode()

        def apply(patch, expected):
            git(repo, "apply", "--cached", "--check", "-", data=patch)
            git(repo, "apply", "--cached", "-", data=patch)
            actual = {}
            for entry in git(repo, "ls-files", "--stage", "-z").split(b"\0")[:-1]:
                mode, _, stage, path = entry.split()
                assert (mode, stage) == (b"100644", b"0")
                actual[path.decode()] = git(repo, "show", ":" + path.decode())
            assert actual == expected, actual
            self.count += 1

        apply(diff, target)
        def staged(*opts):
            return git(repo, "diff", "--cached", "--no-renames", "--no-ext-diff", "--no-textconv",
                       *opts, tree)
        incoming = staged()
        assert incoming.count(b"\ndiff --git ") == 4
        (repo / "same").write_bytes(b"\0\xff")
        git(repo, "add", "same")
        binary = staged("--binary")
        assert b"GIT binary patch" in binary
        git(repo, "restore", "--staged", "--source=" + tree, "same")
        apply(self.run(b"patchset 1 0\n"), source)
        assert git(repo, "write-tree").strip().decode() == tree
        self.close()
        model = Oracle(self, source)
        base = walk(self.store)
        header = b"apply-set main 0 accept\n"
        for bad, code in [
                (binary, b"metadata"),
                (incoming.replace(b"100644", b"100755"), b"metadata"),
                (incoming.replace(b"/dev/null", b"a/no"), b"metadata"),
                (incoming.replace(b"-last\n", b"-lost\n"), b"context"),
                (incoming + incoming, b"duplicate-path"),
                (incoming + b"\0", b"binary")]:
            assert bad != incoming
            reply = self.run(header + bad)
            assert reply.startswith(b"error " + code + b" "), (code, reply)
            assert walk(self.store) == base
            self.count += 1
        edits = b"".join(changes[name] for name in sorted(changes))
        model.derived("accept", "main", header + incoming, target, edits)
        self.expect(b"export 1\n", archive(target))
        self.expect(b"inverse 1\n", reverse_patch(source, target, edits))
        self.expect(header + incoming, b"written 1\n")
        model.reopened()
        model.change("binary", "main", target | {"same": b"\0\xff"}, record("splice", "same", b"\0", b"\0\xff"))
        self.expect(b"patchset 1 2\n", b"error binary 0\n")

    def stage24(self):
        import peer
        program = peer.extract(self.root / "review-peer")
        peer_ir = emit(program)
        base = {"a": b"abc", "empty": b"", "d/b": b"\xff\0"}
        files = base | {"a": b"aQc"}
        model = Oracle(self, base)
        model.fork("f", "review")
        model.change("one", "review", files, record("splice", "a", b"b", b"Q", 1))
        token = hashlib.sha256(b"lease review 1\n" + archive(files)).digest()
        self.expect(b"lease review\n", b"lease 1\n" + token)
        self.close()
        before = walk(self.store)
        dest = self.root / "reviewed"
        dest.mkdir()
        command = [COMPILER, "run", self.ir, "--entry", "materialize", "--engine", self.engine,
                   "--grant", f"store={self.store}", "--grant", f"dest={dest}",
                   "--grant", "input", "--grant", "out", "--grant", "threads=1"]
        for request, expected in [
                (b"reviewed review 0\n" + token, b"error stale 1\n"),
                (b"reviewed review 1\n" + bytes(32), b"error review-token 1\n"),
                (b"reviewed review 1\n" + token, b"tree 3\n")]:
            assert not list(dest.iterdir())
            actual = subprocess.run(command, input=request, timeout=120, check=True,
                                    stdout=subprocess.PIPE).stdout
            assert actual == expected, actual
            self.count += 1
        assert walk(dest / "tree") == files
        comparison = peer.restore(self, COMPILER, peer_ir, dest / "tree", files)
        assert walk(comparison) == files and walk(self.store) == before
        self.source = comparison
        self.expect(b"audit 1\n", b"audit 1 3 0 0 0\npatch 0\ninverse 0\n")
        self.close()
        (comparison / "a").write_bytes(b"aRc")
        forward = record("splice", "a", b"aQc", b"aRc")
        undo = record("splice", "a", b"aRc", b"aQc")
        report = self.run(b"audit 1\n")
        assert report == (b"audit 1 2 0 0 1\nchanged a 3 3 1\n" +
                          f"patch {len(forward)}\n".encode() + forward +
                          f"inverse {len(undo)}\n".encode() + undo), report
        self.count += 1
        assert walk(self.store) == before and walk(comparison) == files | {"a": b"aRc"}
        # Extract the actual reported inverse. Apply it as a normal commit
        # on top of the changed copy, without writing through its grant.
        model.change("changed", "review", walk(comparison), forward)
        model.change("restore", "review", files, report[-len(undo):])
        model.reopened()
        self.expect(b"export 3\n", archive(walk(dest / "tree")))
        self.close()
        self.source = self.root / "source"

    def stage25(self):
        import recovery
        model = Oracle(self, {})
        model.fork("branch", "work")
        patches = [record("create", "a", new=b"A"), record("create", "b"),
                   record("splice", "a", b"A", b"B")]
        trees = [{"a": b"A"}, {"a": b"A", "b": b""}, {"a": b"B", "b": b""}]
        for i, (tree, patch) in enumerate(zip(trees, patches)):
            model.change(str(i), "main", tree, patch)
        plan = b"series work 0 review 1 2 3\n"
        first = b"step work 0 review-1 1\n" + plan
        self.expect(plan, first)
        before = walk(self.store)
        self.expect(plan.replace(b"2 3", b"2 2"), b"error source 2\n")
        self.expect(b"series work 0 x" + b" 1" * 17 + b"\n", b"error series 0\n")
        self.expect(first.replace(b"-1 ", b"-2 "), b"error series-step 0\n")
        assert walk(self.store) == before
        self.close()
        cuts = self.root / "cuts"
        original = self.ir
        self.ir = emit(cuts) if cuts.exists() else recovery.instrument(HERE, cuts, emit)
        recovery.interrupt(self, "durable", first)
        self.ir = original
        model.derived("review-1", "work", first, trees[0], patches[0], 1)
        model.reopened()
        self.expect(plan.replace(b"2 3", b"3 2"), b"error series-conflict 1\n")
        model.change("later", "main", trees[2] | {"later": b""}, record("create", "later"))
        second = b"step work 4 review-2 2\n" + plan
        self.expect(plan, second)
        model.derived("review-2", "work", second, trees[1], patches[1], 2)
        self.close()
        prefix = model.bundle()
        third = b"step work 6 review-3 3\n" + plan
        self.expect(plan, third)
        model.change("drift", "work", trees[1] | {"c": b""}, record("create", "c"))
        self.close()
        before = walk(self.store)
        self.expect(plan, b"error stale 7\n")
        self.expect(third, b"error stale 7\n")
        assert walk(self.store) == before
        self.close()
        self.reset()
        self.expect(b"import\n" + prefix, b"verified 7 2 7\n")
        self.expect(plan, third)
        self.expect(third, b"written 7\n")
        self.close()
        self.expect(plan, b"complete 3 7\n")
        self.expect(first, b"written 4\n")
        self.expect(third, b"written 7\n")
        self.expect(b"export 7\n", archive(trees[-1]))
        self.expect(b"inverse 7\n", record("splice", "a", b"B", b"A"))

    def stage26(self):
        copy = b"abc\0"
        old = {"a": copy, "b": copy, "c": copy, "empty": b"", "k": b"old"}
        new = {"x": copy, "y": copy, "c": copy, "zero": b"", "k": b"new", "z": b"acb\0"}
        model = Oracle(self, old)
        model.fork("side", "copy")
        replacements = (record("splice", "k", b"old", b"new") +
                        record("create", "z", new=new["z"]))
        def patch(x, y):
            return (record("rename", "a", copy, dest=x) + record("rename", "b", copy, dest=y)
                    + record("rename", "empty", dest="zero") + replacements)
        model.change("move", "main", new, patch("x", "y"))
        before = walk(self.store)
        for x, y in (("x", "y"), ("y", "x")):
            request = f"moves 0 1 3\na {x}\nb {y}\nempty zero\n".encode()
            edits = patch(x, y)
            back = reverse_patch(old, new, edits)
            self.expect(request, f"patch {len(edits)}\n".encode() + edits +
                        f"inverse {len(back)}\n".encode() + back + archive(old) + archive(new))
        for bad, response in [(b"a z", b"content 0"), (b"c x", b"pair 0"), (b"a c", b"pair 0"),
                              (b"a x\na y", b"pair 1"), (b"a x\nb x", b"pair 1")]:
            n = 1 + bad.count(b"\n")
            self.expect(f"moves 0 1 {n}\n".encode() + bad + b"\n", b"error " + response + b"\n")
        assert walk(self.store) == before
        model.change("chosen", "copy", new, edits)
        model.change("restore", "copy", old, back)
        model.reopened()
        self.expect(b"export 2\n", archive(new))
        self.expect(b"export 3\n", archive(old))

    def stage27(self):
        from git_fixture import git
        base = {"a": b"old\n", "gone": b"", "raw": b"\0", "other": b"local"}
        selected = {"a": b"new", "d/n": b"text\n", "raw": b"\0", "other": b"local"}
        work = selected | {"raw": b"\0\x01", "other": b"remote"}
        bundle = Oracle(self, work).bundle()
        model = Oracle(self, base)
        (self.source / "gone").unlink()
        for name, body in work.items():
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body)
        before = walk(self.store)
        diff = (HERE / "fixtures" / "selected.diff").read_bytes()
        self.expect(b"stage-git 0 3 directory\nd/n\na\ngone\n", diff)
        self.expect(b"stage-git 0 3 bundle 0\ngone\na\nd/n\n" + bundle, diff)
        self.expect(b"stage-git 0 2 directory\na\nraw\n", b"error binary 0\n")
        self.expect(b"stage-git 0 2 bundle 0\nraw\na\n" + bundle, b"error binary 0\n")
        assert walk(self.store) == before and walk(self.source) == work
        repo = self.root / "selection"
        repo.mkdir()
        git(repo, "init", "-q")
        for name, body in base.items():
            (repo / name).write_bytes(body)
        git(repo, "add", "-A")
        git(repo, "apply", "--cached", "--check", "-", data=diff)
        git(repo, "apply", "--cached", "-", data=diff)
        names = git(repo, "ls-files", "-z").decode().split("\0")[:-1]
        assert {p: git(repo, "show", ":" + p) for p in names} == selected
        self.count += 1
        edits = (record("splice", "a", b"old\n", b"new") + record("remove", "gone") +
                 record("create", "d/n", new=b"text\n"))
        model.derived("selected", "main", b"apply-set main 0 selected\n" + diff, selected, edits)
        self.expect(b"export 1\n", archive(selected))
        model.reopened()
        assert walk(self.source) == work


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("engine", choices=["interpreter", "native"])
    cli.add_argument("--through", type=int, choices=range(1, 28), required=True)
    args = cli.parse_args()
    def deadline(*_):
        raise TimeoutError("request deadline exceeded")

    signal.signal(signal.SIGALRM, deadline)
    completed = 0
    test = None
    try:
        with tempfile.TemporaryDirectory(dir=TARGET) as tmp:
            test = Test(Path(tmp), args.engine)
            try:
                for stage in range(1, args.through + 1):
                    getattr(test, f"stage{stage}")()
                    completed = stage
                    print(f"stage={stage} results={test.count}", flush=True)
            finally:
                test.close()
    except Exception as failure:
        print(args.engine, f"expected={args.through} completed={completed}",
              f"results={test.count if test else 0} failed {failure}")
        raise
    print(args.engine, f"expected={args.through} completed={completed}",
          f"results={test.count} complete")


if __name__ == "__main__":
    main()
