"""Original line records. No external puzzle files or network inputs."""
from itertools import product
from pathlib import Path
from random import Random

SEEDS = range(73001, 73025)
# Seed 73002, retaining only the givens in the first 20 cells.
DEMO = Path(__file__).with_name("unique.txt").read_text(encoding="ascii").rstrip("\n")
OPEN = "4 100000 ................ 10:0,1,2,3 10:4,5,6,7 10:8,9,10,11 10:12,13,14,15"
SOLVED = "1234341221434321"


def nine(seed):
    rng = Random(seed)

    def order():
        return [3 * band + i for band in rng.sample(range(3), 3)
                for i in rng.sample(range(3), 3)]

    rows, cols = order(), order()
    digits = rng.sample(range(1, 10), 9)
    grid = [digits[(3 * r + r // 3 + c) % 9] for r in rows for c in cols]
    free = set(range(81))
    cages = []
    while free:
        cells = [rng.choice(sorted(free))]
        free.remove(cells[0])
        size = rng.choice((2, 2, 3, 3, 4))
        while len(cells) < size:
            frontier = [j for j in sorted(free)
                        if grid[j] not in {grid[i] for i in cells}
                        and any(abs(i // 9 - j // 9) + abs(i % 9 - j % 9) == 1
                                for i in cells)]
            if not frontier:
                break
            cells.append(rng.choice(frontier))
            free.remove(cells[-1])
        total = sum(grid[i] for i in cells)
        cages.append(f"{total}:" + ",".join(map(str, cells)))
    clues = set(rng.sample(range(81), 10 + seed % 7))
    given = "".join(str(d) if i in clues else "." for i, d in enumerate(grid))
    return " ".join(["9", "100000", given] + cages)


def small():
    # Every assignment of blank or 1..4 to cells 0, 6 and 15.
    for a, b, c in product(".1234", repeat=3):
        yield (f"4 100000 {a}.....{b}........{c} 3:0,1 7:2,3 5:4,8 "
               "5:5,6 5:7,11 8:9,13,12 7:10,15,14")
    # Every pair of syntactically valid targets, including impossible sums.
    for x, y in product(range(1, 11), repeat=2):
        yield (f"4 100000 ................ {x}:0,1 {y}:2,3 "
               "10:4,5,6,7 10:8,9,10,11 10:12,13,14,15")


def malformed():
    return [
        "", "5 10 .", OPEN.replace("100000", "-1"), OPEN.replace("100000", "0000000001"),
        OPEN.replace(".", "", 1), OPEN.replace(".", "5", 1), OPEN.replace(".", "0", 1),
        OPEN.split(" 10:")[0], OPEN.replace("10:0", ":0"), OPEN.replace("10:0", "0:0"),
        OPEN.replace("10:0", "11:0"), OPEN.replace("10:0", "10:"),
        OPEN.replace("0,1", "0,0", 1), OPEN.replace("0,1", "4,1", 1), OPEN.replace("0,1", "1", 1),
        OPEN.replace("0,1", "16,1", 1), OPEN.replace("0,1", "0,,1", 1),
        OPEN.replace("0,1,2,3 10:4,", "0,1,2,3,4 10:"), OPEN + ",", OPEN + " ",
        OPEN.replace("..", "11", 1) + " 2:0", OPEN + "\r",
    ]


def fixed():
    return [
        OPEN, OPEN.replace("." * 16, SOLVED), OPEN.replace("..", "11", 1),
        OPEN.replace("." * 16, "1...1..........."),
        OPEN.replace("." * 16, "1....1.........."),
        OPEN.replace("10:0,1,2,3", "3:0,1 6:2,3"),
        "4 100000 1.....1......... 3:0,6 5:1,2 6:3,7 6:4,5 10:8,9,10,11 10:12,13,14,15",
    ]


def limited():
    for record, budgets in [(OPEN, range(23)), (fixed()[1], [0, 1]), (fixed()[2], [0]),
                            (fixed()[5], [6, 7]), (DEMO, [165, 166])]:
        for limit in budgets:
            yield record.replace("100000", str(limit), 1)
