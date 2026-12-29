"""Exercise the actual loss of a better continuation in a scratch source tree."""
import argparse
import shutil
from check import HERE, WORK, controls, run, command

DROP = """
            let mut dominated = false;
            for (other, w) in book.words.iter().enumerate() {
                if w.reading == entry.reading &&
                    (w.base < entry.base || (w.base == entry.base && other < id)) {
                    dominated = true;
                }
            }
            if dominated { continue; }
"""


def compare(engine):
    scratch = WORK / "greedy"
    scratch.mkdir(exist_ok=True)
    for f in HERE.glob("*.vva"):
        shutil.copyfile(f, scratch / f.name)
    file = scratch / "lattice.vva"
    source = file.read_text()
    anchor = "            found.push(matches::word("
    assert source.count(anchor) == 1
    file.write_text(source.replace(anchor, DROP + anchor))
    cases = list(controls())
    data = b"".join(row + b"\n" for row, _ in cases)
    expected = [s.encode() + b"." for _, s in cases]
    for base in (HERE, scratch):
        actual = run(command("run", base / "main.vva", "--engine", engine,
                             "--grant", "input", "--grant", "out"), data)
        (WORK / f"{base.name}-{engine}.txt").write_bytes(actual)
        first, control, tail = actual.split(b".\n")
        assert not tail and control + b"." == expected[1]
        if base == HERE:
            assert first + b"." == expected[0]
        else:
            assert first + b"." != expected[0]
            assert first.startswith("path 4 2\t紙を\nword 0 0 2 0 6 0 0 0\tかみ\t紙\n"
                                    "word 2 2 3 6 9 1 0 4\tを\tを\n".encode())
        print(engine, base.name, first.decode().splitlines()[0],
              "without 髪", control.decode().splitlines()[0])
    print("expected 4 completed 4 results 4 complete, greedy loses exact winner")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["interpreter", "native"])
    compare(parser.parse_args().engine)
