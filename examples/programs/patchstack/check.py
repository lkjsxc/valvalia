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


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("engine", choices=["interpreter", "native"])
    cli.add_argument("--through", type=int, choices=range(1, 3), required=True)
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
