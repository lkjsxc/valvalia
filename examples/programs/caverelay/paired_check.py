from pathlib import Path
from tempfile import TemporaryDirectory

from plan_check import exhaustive
from season_check import SOURCE, compare


def duet(target, run):
    cases = ["11 52 00 2 128 512 ?? ??", "11 52 00 1 128 512 ? ?",
             "55 522 522 1 128 512 ? ?", "11 52 00 3 128 512 ??? ?00",
             "44 77 52 2 128 512 00 ??", "11 522 000 1 128 512 6 ?"]
    edges = 0
    expected = []
    for args in cases:
        answer, _, n = exhaustive("plan " + args)
        expected.append("none" if answer.startswith("none ") else answer)
        edges += n
    assert expected[1] == "none" and all(s.startswith("win") for s in expected[2:])
    cases += ["11 5 0 3 1 100 ??? ???", "11 5 0 3 100 1 ??? ???",
              "11 5 0 3 100 0 ??? ???", "11 5226 0000 1 100 8 ? ?"]
    expected += ["cut", "cut", "cut", "E duet 2 terminal"]
    with TemporaryDirectory(dir=target) as tmp:
        root = Path(tmp)
        (root / "pack").write_text(SOURCE)
        serial = run(root, ["serial " + s for s in cases], 1)
        compare(serial, expected)
        for width in (1, 2):
            compare(run(root, ["duet " + s for s in cases], width), serial)
    print(len(cases), "paired plans match serial at both widths,", edges, "enumerated edges")
