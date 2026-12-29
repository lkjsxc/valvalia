"""A missing waiter dependency must change the decision, with a matching twin."""
from pathlib import Path
from shutil import copyfile
from oracle import expected


def omission(here, work, pair, execute, compare):
    scratch = work / "omission"
    scratch.mkdir(exist_ok=True)
    for path in here.glob("*.vva"):
        copyfile(path, scratch / path.name)
    path = scratch / "edges.vva"
    source = path.read_text()
    old = "if conflicts(waiter, blocker) {"
    assert source.count(old) == 1
    path.write_text(source.replace(old, "if j < row.held && conflicts(waiter, blocker) {"))
    writer, reader = pair
    want = expected(writer)
    control = expected(reader)
    data = (writer + "\n--\n" + reader + "\n").encode()
    actual = execute(scratch / "main.vva", data)
    bad, other, end = actual.split(b"--\n")
    assert not end
    compare("omission-reader", other + b"--\n", control.encode())
    changed = bad.decode() + "--\n"
    assert "cycle 1 2 3 1\n" in want and "9 victim 3\ngrant X 2R@7\n" in want
    assert "7 hold 2 X\n" in control and "9 none\n" in control
    assert "edge X 2R@7 waiter 3W@6\n" in want
    try:
        compare("omission-writer", changed.encode(), want.encode())
    except AssertionError as difference:
        print(f"expected mismatch: {difference}")
    else:
        raise AssertionError("removing waiter edges survived")
    # Demand the exact stale queue, missing edge and lost cycle, including
    # the unchanged suffix after the erroneous no-op.
    prefix = want.split("group 1 2 3\n")[0].replace("edge X 2R@7 waiter 3W@6\n", "")
    stale = prefix.split("8 wait 1 Y\n")[1]
    compare("omission-effect", changed.encode(), (prefix + "9 none\n" + stale + "--\n").encode())
    print("omission: writer lost 2->3, cycle and victim 3, no grant to 2. Reader twin matched.")
