from pathlib import Path
from tempfile import TemporaryDirectory
from itertools import zip_longest

from season_check import SOURCE, compare, decode, levels, trace


def slices(target, run):
    commands, expected = [], []
    for a, b, x, y, keep, skip in [
            ("5226", "0000", "0026", "0000", 2, 2),
            ("5226", "0000", "0226", "0000", 0, 0),
            ("5226", "0000", "5006", "0040", 2, 2),
            ("5226", "0000", "-", "-", 3, 0),
            ("5", "0", "5226", "0000", 1, 1),
            ("-", "-", "-", "-", 0, 0)]:
        left, right = decode(a, b), decode(x, y)
        edited = left[:keep] + right[skip:]
        first = next((i for i, (u, v) in enumerate(zip_longest(left, edited), 1) if u != v), 0)
        board, rows = trace(levels()[11][2], edited)
        commands.append(f"slice 11 {a} {b} {x} {y} {keep} {skip}")
        tracks = (a[:keep] + x[skip:]).strip("-") + " " + (b[:keep] + y[skip:]).strip("-")
        if not edited:
            tracks = "- -"
        expected += [f"slice {first} {rows[-1]}", f"1 0 {tracks} {board.record()} {board.time+1}"]
    for fields, refusal in [
            ("5226 0000 0 0 4 0", "7 past-end"),
            ("- - 52260 00000 0 5", "4 past-end"),
            ("52260 00000 - - 0 0", "2 past-end"),
            ("- - 0 c 0 1", "5 order"),
            ("0 0 0 0 2 0", "6 number"),
            ("0 0 0 0 1 2", "7 number")]:
        commands.append("slice 11 " + fields)
        expected.append("E slice " + refusal)
    with TemporaryDirectory(dir=target) as tmp:
        root = Path(tmp)
        (root / "pack").write_text(SOURCE)
        compare(run(root, commands), expected)
    print("6 slice divergences, scores and partner states, 6 invalid inputs")
