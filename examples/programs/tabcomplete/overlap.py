"""Require the specific extra hit from the overlap mutation and an unchanged end control."""
import shutil
import sys

from check import HERE, TMP, command, compare, execute, overlap


def verify(engine):
    folder = TMP / "overlap"
    folder.mkdir(parents=True, exist_ok=True)
    for path in HERE.glob("*.vva"):
        shutil.copy(path, folder)
    matcher = folder / "search.vva"
    guard = "name.len() >= q.left.len() + q.right.len() && "
    source = matcher.read_text()
    assert source.count(guard) == 1
    matcher.write_text(source.replace(guard, ""))

    case, answer = overlap()
    data = (case + "\n").encode()
    correct = (answer + ".\n").encode()
    print(engine, repr(data), repr(correct))
    compare("original", execute(command(engine, HERE / "main.vva"), data), correct)
    wrong = execute(command(engine, folder / "main.vva"), data)
    print("mutant", repr(wrong))
    assert wrong == correct.replace(b"matches 1\n", b"matches 2\nhit 3:aba 1 0 0: 0 4\n", 1)
    try:
        compare("mutant", wrong, correct)
    except AssertionError as err:
        print("complete 2/2 expected difference", err)
    else:
        raise AssertionError("unchanged oracle accepted overlap")


if __name__ == "__main__":
    verify(sys.argv[1])
