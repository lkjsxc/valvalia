"""Independent byte oracle. Run from the valvalia worktree root."""
import argparse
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
    for path in sorted(program.glob("*.vva")):
        digest.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    ir = TARGET / (digest.hexdigest() + ".vvair")
    if not ir.exists():
        tmp = ir.with_suffix(".part")
        subprocess.run([COMPILER, "ir", program / "main.vva", "-o", tmp],
                       timeout=50, check=True)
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

    def __init__(self, test):
        self.test = test
        self.trees = [test.fixture()]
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


class Test:
    def __init__(self, root, engine):
        self.root = root
        self.engine = engine
        self.count = 0
        self.ir = emit(HERE)
        self.reset()

    def reset(self):
        self.source = self.root / "source"
        self.store = self.root / "store"
        for path in (self.source, self.store):
            if path.exists():
                shutil.rmtree(path)
            path.mkdir(mode=0o700)

    def run(self, request):
        return subprocess.run(
            [COMPILER, "run", self.ir, "--engine", self.engine,
             "--grant", f"source={self.source}", "--grant", f"store={self.store}",
             "--grant", "input", "--grant", "out"],
            input=request, stdout=subprocess.PIPE, check=True, timeout=25).stdout

    def expect(self, request, expected):
        actual = self.run(request)
        if actual != expected:
            raise AssertionError((request[:80], actual[:120], expected[:120]))
        self.count += 1

    def rejected_init(self, error):
        actual = self.run(b"init\n")
        assert actual.startswith(b"error " + error + b" "), actual
        assert not list(self.store.iterdir())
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
        (self.source / "0").write_bytes(b"x" * 65537)
        self.rejected_init(b"size")
        (self.source / "0").write_bytes(b"x" * 65536)
        self.expect(b"init\n", b"written 0\n")
        self.expect(b"export 0\n", archive(walk(self.source)))


    def fixture(self):
        self.reset()
        shutil.copytree(HERE / "fixture", self.source, dirs_exist_ok=True)
        self.expect(b"init\n", b"written 0\n")
        return walk(self.source)

    def wrong(self):
        tree = self.fixture()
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
        refused = subprocess.run([COMPILER, "check", forget], capture_output=True, timeout=25)
        assert refused.returncode and b":9:15: E_OBLIGATION cannot drop tx" in refused.stderr, refused
        subprocess.run([COMPILER, "run", cancel, "--engine", self.engine], check=True, timeout=25)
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


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("engine", choices=["interpreter", "native"])
    cli.add_argument("--through", type=int, choices=range(1, 4), required=True)
    args = cli.parse_args()
    completed = 0
    test = None
    try:
        with tempfile.TemporaryDirectory(dir=TARGET) as tmp:
            test = Test(Path(tmp), args.engine)
            for stage in range(1, args.through + 1):
                getattr(test, f"stage{stage}")()
                completed = stage
    except Exception as failure:
        print(args.engine, f"expected={args.through} completed={completed}",
              f"results={test.count if test else 0} failed {failure}")
        raise
    print(args.engine, f"expected={args.through} completed={completed}",
          f"results={test.count} complete")


if __name__ == "__main__":
    main()
