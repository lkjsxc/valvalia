from pathlib import Path
from tempfile import TemporaryDirectory

from history_check import RUNS, saved
from season_check import FIX, SOURCE, compare, decode, levels, trace


def transfers(target, run):
    guest = (FIX / "guest.pack").read_text()
    catalog = levels(guest)
    records = []
    for i, (key, x, y) in enumerate([(91, "20000", "52226"), (78, "5226", "0000"),
                                     (64, "5226", "0000")], 1):
        board, rows = trace(catalog[key][2], decode(x, y))
        assert board.status == 1
        records.append(f"record {i} {key} {x} {y} {board.record()} {rows[-1]}")
    foreign = "\n".join([f"season1 {len(guest)}", guest, *records, "open 91 64 78", ""])
    with TemporaryDirectory(dir=target) as tmp:
        root = Path(tmp)
        (root / "pack").write_text(SOURCE)
        (root / "guest.pack").write_text(guest)
        source, dest = root / "guest.campaign", root / "campaign"
        source.write_text(foreign)
        compare(run(root, ["begin"]), ["open 11"])
        empty = dest.read_bytes()
        compare(run(root, ["import 0 1 22", "import 0 2 11 3 11", "import 0 2 11 2 11"]),
                ["E record 2 locked", "E import 5 mission", "E import 4 duplicate"])
        assert dest.read_bytes() == empty
        source.write_text(foreign.replace("open 91", "open 92"))
        compare(run(root, ["import 0 2 11"]), ["E campaign 0 mismatch"])
        assert dest.read_bytes() == empty
        source.write_text(foreign)
        compare(run(root, ["import 0 2 11 1 22", "import 0 2 11"]),
                ["import 2 1 1 2", "E import 1 stale"])
        text, audit, _ = saved([RUNS[0], RUNS[3]])
        compare(run(root, ["audit"]), audit)
        assert dest.read_text() == text and source.read_text() == foreign
        print("partial import remapped 2 of 3 attempts, 5 refusals and fresh replay")
