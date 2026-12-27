"""Cross-check recordings, save transactions, divergence and branch editing."""
from pathlib import Path

from oracle import Board

LEVELS = [
    "M 5 1 9 0 2 2 4 00002 10000",
    "M 7 1 5 0 2 3 3 0570682 0001000",
    "M 4 1 5 0 0 1 0 3002 0100",
]


def score(s):
    return f"Q {s.delivered} {s.time} {s.energy()}"


def states(mission, a, b):
    rows = [Board(mission)]
    for x, y in zip(a, b, strict=True):
        rows.append(rows[-1].advance((int(x, 12), int(y, 12)))[0])
    return rows


def saved(mission, a, b, s):
    return f"D{mission[1:]} {a or '-'} {b or '-'} {s.record()}"


def campaign(batch):
    fixture = Path(__file__).with_name("fixtures") / "campaign.txt"
    lines = fixture.read_text().splitlines()
    for index, level in enumerate(LEVELS):
        open_cmd, replay, query = lines[index*3:index*3+3]
        assert open_cmd == f"C {index+1}" and query == "Q"
        _, a, b = replay.split()
        rows = states(level, a, b)
        finish = rows[-1]
        assert finish.status == 1 and finish.time == finish.limit
        batch.add(open_cmd, rows[0].record())
        batch.add(replay, finish.record())
        batch.add(query, score(finish))
        batch.add("P", replay)
        batch.add("V", saved(level, a, b, finish))
        batch.add("J " + replay[2:], f"J 0 0 0 {score(finish)}")
        for tick, board in enumerate(rows):
            batch.add(f"F {tick}", board.record())
        batch.add("S", finish.record())

        # Rebuild from scratch on every turn, including a terminal save.
        batch.start(level)
        for tick, board in enumerate(rows):
            dump = saved(level, a[:tick], b[:tick], board)
            batch.add("V", dump)
            batch.add(dump, board.record())
            if tick < finish.time:
                batch.tick(int(a[tick]), int(b[tick]))
        assert batch.board.record() == finish.record()
        batch.add("U 1", rows[-2].record())
        batch.board = rows[-2]
        batch.tick(0, 0)
        assert batch.board.status == 2
        batch.add("P", f"R {a[:-1]}0 {b[:-1]}0")
        batch.add("J " + replay[2:], f"J {len(a)} {len(a)} 2 {score(finish)}")
        batch.add("U 1", rows[-2].record())
        batch.board = rows[-2]
        batch.tick(int(a[-1]), int(b[-1]))
        batch.add("S", finish.record())
        batch.add(f"R {a}0 {b}0", "E R 1 past-end")
        batch.add("S", finish.record())

        # Reject each inconsistent saved field before replacing a live game.
        batch.add("R - -", rows[0].record())
        for i in range(12, 24):
            words = dump.split()
            words[i] = "99"
            batch.add(" ".join(words), f"E D {i} mismatch")
            batch.add("S", rows[0].record())
        words = dump.split()
        words[11] = b[:-1] + "0"
        batch.add(" ".join(words), "E D 14 mismatch")
        words[1] = "11"
        batch.add(" ".join(words), "E D 1 number")
        batch.add("S", rows[0].record())

    for cmd, error in [
        ("U 0", "U 1 history"), ("U 1", "U 1 history"), ("F 1", "F 1 history"),
        ("C 0", "C 1 level"), ("R 0 00", "R 2 sync"), ("R 0 c", "R 2 order"),
        ("R " + "1"*41 + " -", "R 1 length"), ("D 0", "D 2 arity"),
    ]:
        batch.add(cmd, "E " + error)
    batch.start("M 4 1 40 0 4 1 4 0402 0001")
    batch.tick(1, 0)
    batch.add("J 4 0", "J 1 0 0 Q 0 1 8")
    batch.add("J 9 0", "J 1 1 1 Q 0 1 7")
    batch.add("J - -", "J 1 1 2 Q 0 0 8")
    batch.add("U 1", Board("M 4 1 40 0 4 1 4 0402 0001").record())
    batch.board = Board("M 4 1 40 0 4 1 4 0402 0001")
    batch.tick(9, 2)
    batch.add("P", "R 9 2")
    batch.add("R 2 2", states("M 4 1 40 0 4 1 4 0402 0001", "2", "2")[-1].record())
    batch.add("R 9 2", batch.board.record())
    batch.add("R b a", states("M 4 1 40 0 4 1 4 0402 0001", "b", "a")[-1].record())
    batch.add("P", "R b a")
    zeros = "0" * 40
    batch.add(f"R {zeros} {zeros}", states("M 4 1 40 0 4 1 4 0402 0001", zeros, zeros)[-1].record())
    batch.add("U 40", Board("M 4 1 40 0 4 1 4 0402 0001").record())
