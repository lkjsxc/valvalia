from pathlib import Path
from tempfile import TemporaryDirectory

from history_check import RUNS, saved
from season_check import SOURCE, compare


def brackets(target, run):
    with TemporaryDirectory(dir=target) as tmp:
        root = Path(tmp)
        (root / "pack").write_text(SOURCE)
        text, _, boards = saved(RUNS)
        (root / "campaign").write_text(text)
        scores = {i: (-b.delivered, b.time, -b.energy()) for i,b in enumerate(boards, 1)}
        draw = root / "draw"
        for seed, start in [(0, [2, 1]), (3, [4, 3, 2, 1]), (65535, list(range(1, 9)))]:
            live = start[seed % len(start):] + start[:seed % len(start)]
            stage = 1
            rows = [f"bracket {seed} {len(live)}"]
            while len(live) > 1:
                next_round = []
                for a, b in zip(live[::2], live[1::2]):
                    lead = 0 if scores[a] == scores[b] else 1 if scores[a] < scores[b] else 2
                    winner = min((a,b), key=lambda n: (scores[n], n))
                    rows.append(f"match {stage} {a} {b} {lead} {winner}")
                    next_round.append(winner)
                live = next_round
                stage += 1
            rows.append(f"champion {live[0]}")
            request = f"{seed} " + " ".join(map(str, start))
            compare(run(root, ["bracket " + request]), rows)
            assert draw.read_text() == f"draw1 {request}\n" + "\n".join(rows) + "\n" + text
            compare(run(root, ["redraw"]), rows)
        old = draw.read_text()
        compare(run(root, ["bracket 1 2 2", "bracket 3 1 2 3", "bracket 0 1 10"]),
                ["E bracket 0 duplicate", "E bracket 0 size", "E show 1 unknown"])
        assert draw.read_text() == old
        draw.write_text(old.replace("champion ", "champion 0"))
        compare(run(root, ["redraw"]), ["E redraw 0 mismatch"])
        print("3 brackets replayed, 11 matches, 4 refusals including altered champion")
