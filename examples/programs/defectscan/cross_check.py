"""Trace prefix keys and reject a perimeter-only regression."""
import itertools
import re
import shutil

from oracle import components, replies


def trace(rows, rule, cuts):
    output = replies(rows, rule)
    bounds = [0, *cuts, len(rows[0])]
    for y, row in enumerate(rows):
        keys = {pixel: value[:2] for value, pixels in components(rows[:y + 1], rule)
                for pixel in pixels if pixel[0] == y}
        lines = []
        for strip, (start, stop) in enumerate(zip(bounds, bounds[1:])):
            for local, span in enumerate(re.finditer("#+", row[start:stop])):
                left, right = start + span.start(), start + span.end()
                first, column = keys[y, left]
                lines.append(f"key {y} {strip} {local} {left} {right} {first} {column}\n")
        output[y] = "".join(lines) + output[y]
    return "".join(output)


def build(rolls, mode="trace"):
    data, expected = [], []
    for rows, rule, cuts in rolls:
        layout = ",".join(map(str, cuts)) or "-"
        data.extend([f"{len(rows[0])} {rule} {layout} {mode}", *rows, "end"])
        expected.append(trace(rows, rule, cuts))
    return ("\n".join(data) + "\n").encode(), "".join(expected).encode()


def small():
    for values in itertools.product(".#", repeat=9):
        rows = ["".join(values[y:y + 3]) for y in [0, 3, 6]]
        for rule in [4, 8]:
            for cuts in [[], [1], [2], [1, 2]]:
                yield rows, rule, cuts


def wide():
    for rule in [4, 8]:
        for rows in [
            ["#..#..#..#", "##########", "........##", ".........#"],
            ["#.........", "#####.....", "....####..", ".......###"],
            [".#...#..#.", "..#.#..#..", "..........", ".#.....##."],
            ["##########", "##########", "..#...#...", "##########"],
        ]:
            yield rows, rule, [2, 5, 8]


def exhaustive(check):
    rolls = [*small(), *wide()]
    assert len(rolls) == 4104
    data, expected = build(rolls)
    check.expect("masked prefixes", data, expected, size=len(rolls))
    print("checked 4096 mask/rule/layout combinations and 8 wider rolls")


def square(check, here, call, same):
    data = (here / "fixtures/square.in").read_bytes()
    expected = (here / "fixtures/square.out").read_bytes()
    same("written square", "".join(replies(["##", "##"], 4)).encode(), expected)
    actual = call(check.command, data)
    same("square", actual, expected)
    copy = check.root / "mutant"
    copy.mkdir()
    for path in here.glob("*.vva"):
        shutil.copy(path, copy)
    source = copy / "boundary.vva"
    original = source.read_text()
    site = "forest.connect(a, b, 1, balance);"
    assert original.count(site) == 1
    source.write_text(original.replace(site, "if !forest.connected(a, b) { " + site + " }"))
    bad = call(check.compile(copy / "main.vva", "wrong"), data)
    try:
        same("mutated square", bad, expected)
    except AssertionError:
        same("exact perimeter mutation", bad, expected.replace(b" 8\n", b" 10\n"))
    else:
        raise AssertionError("wrong perimeter survived")
    print("square accepted", actual.decode().strip().replace("\n", " / "))
    print("square mutant rejected", bad.decode().strip().replace("\n", " / "))
    check.count += 2
