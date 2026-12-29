"""Run only the two-line regression, changing one removal in a scratch copy."""
from check import HERE, ROOT, Suite, regression, run
import difflib
import os
from pathlib import Path
import shutil
import sys
import tempfile


def demo(engine, work):
    t = Suite(work)
    regression(t)
    oracle = "".join(t.expected)
    (work / "expected").write_text(oracle)
    changed = work / "mutant"
    changed.mkdir()
    for f in HERE.glob("*.vva"):
        shutil.copyfile(f, changed / f.name)
    f = changed / "coverage.vva"
    code = f.read_text()
    removal = "index.lines[*position].remove(job);"
    assert code.count(removal) == 1
    f.write_text(code.replace(removal, "// stale contribution survives"))
    v = Path(os.environ["VALVALIA_COMPILER"])
    for root in (HERE, changed):
        argv = [v, "run", root / "main.vva", "--no-store", "--library-dir",
                v.parent / "library", "--engine", engine, "--grant", "input",
                "--grant", f"files={work}", "--grant", "out"]
        got = run(argv, input="".join(t.commands).encode()).decode()
        if root == HERE:
            assert got == oracle
            print(engine, "correct version matched all three snapshots")
            continue
        same, final = oracle.rsplit("A 2 accepted\n", 1)
        assert got == same + "A 2 accepted\n" + (
            "f 4 hit 3 1 A=1 sole A\nf 5 hit 3 1 B=1 sole B\n"
            "file f 2/2 0 6 2\ntotal 2/2 0 6 2 pass\nmisses 0\n.\n")
        assert "f 4 miss 2 0\nf 5 hit 2 1 B=1 sole B" in final and " fail\n" in final
        print("".join(difflib.unified_diff(oracle.splitlines(True), got.splitlines(True),
                                           fromfile="correct", tofile="stale")))
        print(engine, "complete, 2 versions, stale retry rejected by unchanged oracle")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=ROOT / "target") as tmp:
        demo(sys.argv[1], Path(tmp))
