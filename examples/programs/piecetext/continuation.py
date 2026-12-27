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
