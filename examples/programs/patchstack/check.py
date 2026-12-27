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


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("engine", choices=["interpreter", "native"])
    cli.add_argument("--through", type=int, choices=range(1, 2), required=True)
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
