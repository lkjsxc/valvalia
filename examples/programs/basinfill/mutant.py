"""Patch only queue propagation. Never change the expected answers."""
import shutil

DIAGONAL = """
        for vertical in [compass::NORTH, compass::SOUTH] {
            if let Some(middle) = compass::step(g, event.cell, vertical) {
                for side in [compass::WEST, compass::EAST] {
                    if let Some(diagonal) = compass::step(g, middle, side) {
                        if s.owns(g, diagonal) {
                            lower(g, s, q, diagonal, event.level);
                        }
                    }
                }
            }
        }
"""


def patch(directory, tmp):
    for path in directory.glob("*.vva"):
        shutil.copy(path, tmp)
    flood = tmp / "flood.vva"
    code = flood.read_text()
    anchor = "        work.visited += 1;"
    assert code.count(anchor) == 1
    flood.write_text(code.replace(anchor, anchor + DIAGONAL))
    return tmp / "main.vva"


def cases(source, oracle):
    for frame in source.strip().split("\n.\n"):
        grid = [list(map(int, row.split())) for row in frame.splitlines()[1:]]
        yield frame, oracle.fill(grid, 1), False


def compare(actual, expected):
    # The only differences are center spill, center depth, total and argmax.
    wrong = expected.replace(b"spill [9, 9, 9]\nspill [9, 9, 9]",
                             b"spill [9, 1, 9]\nspill [9, 9, 9]", 1)
    wrong = wrong.replace(b"depth [0, 8, 0]", b"depth [0, 0, 0]")
    wrong = wrong.replace(b"volume 8 deepest 4", b"volume 0 deepest 0")
    assert actual != expected and actual == wrong, (expected, actual)
    print("diagonal rejected center spill/volume 9/8 -> 1/0, side control 1/0 unchanged")
