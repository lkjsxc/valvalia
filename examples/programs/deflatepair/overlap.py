"""Run the exact same fixture and oracle before and after one scratch mutation."""
from pathlib import Path
import shutil
import sys
import tempfile

from check import COMPILER, HERE, run

SOURCE = "let byte = self.ring[source];"
MUTANT = "let byte = if i >= distance { 0u8 } else { self.ring[source] };"
REQUEST = (HERE / "fixtures/overlap.txt").read_bytes()


def main(engine):
    with tempfile.TemporaryDirectory(dir="target") as td:
        scratch = Path(td)
        for src in HERE.glob("*.vva"):
            shutil.copy(src, scratch)
        cmd = [COMPILER, "run", scratch / "main.vva", "--engine", engine,
               "--grant", "input", "--grant", "out"]
        model = scratch / "model"
        run(["rustc", "--edition=2021", HERE / "model.rs", "-o", model], b"")
        oracle = run([model], REQUEST)
        assert oracle == b"41414141414141\n"
        for wrong in (False, True):
            if wrong:
                history = scratch / "history.vva"
                code = history.read_text()
                assert code.count(SOURCE) == 1
                history.write_text(code.replace(SOURCE, MUTANT))
            actual = run(cmd, REQUEST)
            print(engine, REQUEST.strip(), "wrong" if wrong else "original",
                  actual.strip(), "PASS" if actual == oracle else "FAIL")
            if wrong:
                assert actual == b"41410000000000\n"
            else:
                assert actual == oracle


if __name__ == "__main__":
    main(sys.argv[1])
