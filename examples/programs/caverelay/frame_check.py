"""Join a byte-checked copy of Row Query's bounded frame with Cave Relay."""
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from audit_check import PEER
from history_check import RUNS, saved
from season_check import compare
from view_check import execute, refuse

PIN = "40cb3efbd5e0877609a0f0009494f28df9aebe4b"


def stage(root, here, entry, *modules):
    tar = root / "row.tar"
    subprocess.run(["git", "archive", "-o", tar, PIN, PEER, "LICENSE", "NOTICE"],
                   check=True, timeout=30)
    subprocess.run(["tar", "-xf", tar, "-C", root], check=True, timeout=30)
    for name in [f"{PEER}/frame.vva", "LICENSE", "NOTICE"]:
        raw = subprocess.check_output(["git", "show", f"{PIN}:{name}"], timeout=30)
        assert (root / name).read_bytes() == raw
    shutil.copy(root / PEER / "frame.vva", root)
    shutil.copy(here / "ranked.vva", root)
    for name in ("finish", *modules):
        shutil.copy(here / f"fixtures/{name}.vva", root)
    shutil.copy(here / f"fixtures/{entry}.vva", root / "main.vva")


def sample():
    boards = saved(RUNS)[2]
    data, rows = [], []
    for league, slots in enumerate([[1, 2, 4, 7, 9, 1], [2, 4, 2]], 1):
        wins = []
        for i, slot in enumerate(slots, 1):
            b = boards[slot-1]
            assert b.status == 1
            score = b.delivered, b.time, b.energy()
            data.append(" ".join(map(str, (league, i, *score))))
            wins.append(((-score[0], score[1], -score[2]), i, score))
        keys = sorted(k for k, _, _ in wins)
        for j, (key, _, _) in enumerate(sorted(wins)):
            recent = sorted(wins)[max(0, j-2):j+1]
            items = " ".join(f"{slot}:{d}:{t}:{e}" for _, slot, (d,t,e) in recent)
            charges = " ".join(str(score[2]) for _, _, score in recent)
            rows.append(f"{league} {1 + keys.index(key)} {items} / {charges}")
    return "\n".join(data) + "\n", rows


def frames(here, target, compiler, emit, engine, timeout, invoke):
    with TemporaryDirectory(dir=target) as tmp:
        root = Path(tmp)
        stage(root, here, "frames")
        data, expected = sample()
        compare(execute(compiler, emit(root), engine, timeout, data), expected)
        print(PIN, "two ordered types, nine complete windows with ties and eviction")


def batches(here, target, compiler, emit, engine, timeout, invoke):
    with TemporaryDirectory(dir=target) as tmp:
        root = Path(tmp)
        stage(root, here, "lazy", "adapter")
        data, expected = sample()
        lines = [row.split(" /")[0] for row in expected]
        ir = emit(root)
        for records, rows in [("", []), (data, lines),
                              (data + "2 0 0 40 0\n", lines + ["error 2"])]:
            compare(execute(compiler, ir, engine, timeout, records),
                    [*rows[:4], ".", *rows[4:], ".", "."])
        path = root / "adapter.vva"
        text = path.read_text()
        path.write_text(text.replace("pub fn windows<T: Ordered<Key = usize>",
                                     "pub fn windows<T: Ordered<Key = u32>"))
        refuse(compiler, root / "main.vva", timeout, "E_TRAIT associated-type equality binding")
