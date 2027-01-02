"""Prove that the unchanged byte oracle kills a center-only decoder."""
import shutil
import fcntl
import sys
from check import COMPILER, FLAGS, GRANTS, HERE, TMP, compare, run


def verify(engine):
    scratch = TMP / "center"
    scratch.mkdir(parents=True, exist_ok=True)
    lock = (TMP / "active").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    for path in HERE.glob("*.vva"):
        shutil.copyfile(path, scratch / path.name)
    sample = scratch / "sampling.vva"
    original = sample.read_text()
    old = "mask.count_ones() >= 2"
    assert original.count(old) == 1
    sample.write_text(original.replace(old, "mask & 2 != 0"))
    path = HERE / "fixtures" / "center.txt"
    data = path.read_bytes()
    expected = path.with_suffix(".out").read_bytes()
    assert expected.count(b"0 false false") == 2
    args = [*FLAGS, "--engine", engine, *GRANTS]
    good = run([COMPILER, "run", HERE / "main.vva", *args], data)
    compare("majority", good, expected)
    bad = run([COMPILER, "run", scratch / "main.vva", *args], data)
    difference = expected.replace(b"0 false false", b"1 true false", 1)
    compare("center-only exact difference", bad, difference)
    try:
        compare("center-only", bad, expected)
    except AssertionError as e:
        print("expected mismatch", e)
    else:
        raise AssertionError("center-only decoder escaped")
    print(f"{engine} majority\n{good.decode()}center-only\n{bad.decode()}", end="")
    print("center expected=4 completed=4 results=4 missing=0 complete")


if __name__ == "__main__":
    verify(sys.argv[1])
