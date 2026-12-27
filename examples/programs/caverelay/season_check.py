"""Independent scenario and replay expectations, never reading product output as truth."""
from pathlib import Path
from tempfile import TemporaryDirectory

from oracle import Board

FIX = Path(__file__).resolve().parent / "fixtures"
SOURCE = (FIX / "pack").read_text()
DEMO = (FIX / "season.txt").read_text().splitlines()


def levels(source=SOURCE):
    result = {}
    for line in source.splitlines()[1:]:
        key, name, needs, cargo, budget, *fields = line.split()
        if budget != "-":
            fields[3] = budget
        board = Board(" ".join(fields))
        assert board.total == int(cargo)
        result[int(key)] = (name, int(needs), board)
    return result


def decode(a, b):
    assert len(a) == len(b)
    return [] if a == b == "-" else [(int(x, 12), int(y, 12)) for x, y in zip(a, b)]


def trace(board, pairs):
    rows = [board.record()]
    for a, b in pairs:
        board, mask = board.advance((a, b))
        rows.append(f"T {a} {b} {mask} {board.record()}")
    rows.append(f"Q {board.delivered} {board.time} {board.energy()}")
    return board, rows


def compare(got, want):
    for i, (left, right) in enumerate(zip(got, want)):
        assert left == right, (i, left, right)
    assert len(got) == len(want), (len(got), len(want), got[-3:])


def season(stage, target, run, compiler, emit, engine):
    with TemporaryDirectory(dir=target) as temp:
        root = Path(temp)
        pack = root / "pack"
        pack.write_text(SOURCE)
        if stage in (10, 11):
            from history_check import RUNS, saved
            (root / "campaign").write_text(saved(RUNS)[0])
        if stage == 5:
            commands, expected = [], []
            for line in DEMO:
                _, key, a, b = line.split()
                board = levels()[int(key)][2]
                waits = "0" * board.limit
                for x, y, status in [(a, b, 1), (waits, waits, 2)]:
                    final, rows = trace(board, decode(x, y))
                    assert final.status == status
                    commands.append(f"play {key} {x} {y}")
                    expected += rows
            compare(run(root, commands), expected)
            first = SOURCE.splitlines()[1] + "\n"
            sixteen = "relay1\n" + "".join(first.replace("11 ", f"{i} ") for i in range(1, 17))
            for source, error in [
                (SOURCE.replace("relay1", "relay2"), "0 version"),
                (SOURCE + first, "0 duplicate"),
                (SOURCE.replace("Drift 0", "Drift 22"), "2 cycle"),
                (SOURCE.replace("Drift 0", "Drift 99"), "1 unknown"),
                (SOURCE.replace("Drift 0 1", "Drift 0 2"), "3 objective"),
                (sixteen + first, "0 size"),
                (SOURCE.ljust(8193), "0 length"),
            ]:
                pack.write_text(source)
                compare(run(root, ["play 11 - -"]), ["E pack " + error])
            pack.write_text(sixteen.rstrip().ljust(8192))
            compare(run(root, ["play 16 - -"]), trace(levels()[11][2], [])[1])
            pack.write_text(SOURCE)
            print("pack 7 wins 7 losses", len(expected), "records, 7 refusals, 16 levels/8192 bytes")
        if stage == 6:
            from plan_check import plans
            plans(run, root)
        if stage == 7:
            from resume_check import interruptions
            interruptions(run, root)
        if stage == 9:
            from history_check import history
            history(run, root)
        if stage == 10:
            from audit_check import audit
            audit(run, root, target, compiler, emit, engine)
        if stage == 11:
            from editor_check import edits
            edits(run, root)
        if stage == 12:
            from challenge_check import challenges
            challenges(run, root)
