"""Require an exact false acceptance from the edited-tokens-only variant."""
from pathlib import Path
import shutil
import sys
import tempfile
from check import FIX, HERE, compare, invoke, session


def witness(engine, mode):
    with tempfile.TemporaryDirectory(dir="target") as tmp:
        root = Path(tmp).resolve()
        app = root / "app"
        app.mkdir()
        for source in HERE.glob("*.vva"):
            shutil.copyfile(source, app / source.name)
        if mode == "edited":
            file = app / "conflict.vva"
            s = file.read_text()
            marker = "old.id != new.id || (old.id == 0 && before != after)"
            assert s.count(marker) == 1
            file.write_text(s.replace(marker, "before != after && (" + marker + ")"))
        paths = ["capture.py", "capture.cmd"]
        for path in paths:
            shutil.copyfile(FIX / path, root / path)
        source, script = [(root / p).read_text() for p in paths]
        want = session(source, script) + "end\n"
        assert " 4 16 y " in want
        result = invoke(engine, root, paths, app / "main.vva")
        print(engine, mode, "oracle", want, "observed", result)
        if mode == "correct":
            compare(result, want, engine)
        else:
            assert result != want
            compare(result, "request 1 0 1\npreview 2\nedit 7 16 17 x y\nedit 18 65 66 x y\nend\n", engine)
        print("expected=1 completed=1 missing=0 complete")


if __name__ == "__main__":
    witness(*sys.argv[1:])
