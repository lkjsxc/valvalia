"""Checks for the continuation of Piece Text."""
from pathlib import Path
import tempfile
from check import HERE, emit, encoded
from family import Family
from review import describe, git_ranges
from restart import script


def sparse(suite, tree):
    with tempfile.TemporaryDirectory(dir=suite.root) as temp:
        root = Path(temp)
        rows = [f"{i}\n".encode() for i in range(650)]
        for old, new, spans in [
            (b"a\nb\na\n", b"a\na\nb\n", [(1, 2, 1, 1), (3, 3, 2, 3)]),
            (b"z\n" * 8, b"", [(0, 8, 0, 0)]),
            (b"z\n" * 9, b"", None),
            (b"".join(rows), b"X\n" + b"".join(rows[1:-1]) + b"Y\n", "git"),
        ]:
            f = Family(tree, {"a": old.decode()})
            f.open("a")
            f.docs[1].batch([(0, len(old), new.decode())])
            f.update(1)
            if spans is None:
                f.check("sparse 1 1 0", "sparse distance 9", True)
            else:
                if spans == "git":
                    spans = git_ranges(root, old, new)
                else:
                    f.check("hunks 1 1 0", describe(old, new, spans))
                f.check("sparse 1 1 0", describe(old, new, spans))
            f.run(suite)
        (root / "a").write_bytes(b"\n" * 14000)
        out = root / "out"
        out.mkdir()
        suite.run(root, out, script(["workspace/1", "open a", "sparse 1 0 0"]),
                  ["ok 1", "err sparse band 266019"])


def budget(suite, tree):
    import shutil
    with tempfile.TemporaryDirectory(dir=suite.root) as folder:
        root = Path(folder)
        for path in HERE.glob("*.vva"):
            shutil.copy(path, root)
        path = root / "multi.vva"
        source = path.read_text()
        assert source.count("total += count;") == 1
        path.write_text(source.replace("total += count;", "if seen.len() == 1 { total += count; }"))
        wrong = emit(root)
        for wrap in (False, True):
            op = "wrap" if wrap else "multi"
            for count in (32, 33):
                f = Family(tree, {"a": "a"*32, "b": "b"*count})
                f.open("a")
                f.open("b")
                cmd = "wrap x28 x29" if wrap else "multi"
                for i, size in [(1, 32), (2, count)]:
                    cmd += f" {i} 0 {size}"
                    for j in range(size):
                        cmd += f" 0 {j} 0 {j+1}" + ("" if wrap else " x7a")
                total = (32 + count) * (3 if wrap else 1)
                if count == 33:
                    f.check(cmd, f"{op} ranges 65", True)
                    f.run(suite)
                    try:
                        f.run(suite, ir=wrong)
                    except AssertionError as exc:
                        assert exc.args == ((4, cmd.encode()[:100], f"err {op} ranges 65", f"ok {total}"),), exc
                    else:
                        raise AssertionError("second head uncharged")
                    f.commands = f.commands[:-2]
                    f.expected = f.expected[:-2]
                for i, doc in f.docs.items():
                    doc.batch([(j, j+1, f"({c})" if wrap else "z") for j, c in enumerate(doc.text)])
                    f.version[i] += 1
                f.check(cmd, total)
                for i, doc in f.docs.items():
                    doc.travel()
                    f.update(i)
                if count == 32:
                    f.run(suite)
                f.run(suite, ir=wrong)
                print(op, count+32, "both heads checked")


def projection(suite, tree):
    f = Family(tree, {"a": "a\nkeep\nb", "b": "x\nkeep\ny", "c": ""})
    for name in "abc":
        f.open(name)
    f.docs[2].batch([(0, 0, "😀"), (7, 7, "終")])
    f.update(2)
    f.docs[3].batch([(0, 0, "😀x\n終y")])
    f.version[3] += 1
    f.check("clip 3 0 1 0 2 1", "x610a xf09f9880780a|x62 xe7b58279")
    f.docs[3].travel()
    f.update(3)
    f.run(suite)
