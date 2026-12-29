"""Change one expression in a scratch copy and require the exact wrong frames."""
import shutil
import sys
from check import V, TMP, HERE, FLAGS, GRANTS, fixture, run, compare
from oracle import expected


def test(engine):
    source, answer = fixture("interrupt")
    if expected(source) != answer:
        raise ValueError("incorrect fixture")
    scratch = TMP / "old-target"
    scratch.mkdir(exist_ok=True)
    for path in HERE.glob("*.vva"):
        shutil.copy(path, scratch)
    path = scratch / "playback.vva"
    original = path.read_text()
    needle = "let start = board.claims[i].level;"
    if original.count(needle) != 1:
        raise ValueError("mutation site changed")
    path.write_text(original.replace(needle, "let start = board.claims[i].fade.target;"))
    wrong = answer.replace("2 1 50 50", "2 1 100 100").replace("3 1 25 25", "3 1 50 50")
    for folder in (HERE, scratch):
        cmd = [V, "run", folder / "main.vva", *FLAGS, "--engine", engine, *GRANTS]
        result = run(cmd, source.encode())
        print(engine, folder.name, result.decode(), sep="\n")
        try:
            compare(engine, [(source, answer)], result)
        except ValueError:
            if folder == HERE or result != (wrong + ".\n").encode():
                raise
        else:
            if folder == scratch:
                raise ValueError("wrong version escaped")
    print("complete expected=2 completed=2 results=2 correct=1 exact_rejection=1 missing=0")


if __name__ == "__main__":
    test(sys.argv[1])
