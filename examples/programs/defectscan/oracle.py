"""Pixel reference independent of scanline runs and group merging."""
SIDES = ((1, 0), (-1, 0), (0, 1), (0, -1))


def components(rows, rule=4):
    neighbors = SIDES if rule == 4 else SIDES + ((1, 1), (-1, 1), (1, -1), (-1, -1))
    black = {(y, x) for y, row in enumerate(rows)
             for x, value in enumerate(row) if value == "#"}
    seen = set()
    for key in sorted(black):
        if key in seen:
            continue
        pending = [key]
        points = {key}
        perimeter = 0
        while pending:
            y, x = pending.pop()
            perimeter += sum((y + dy, x + dx) not in black for dy, dx in SIDES)
            for dy, dx in neighbors:
                p = (y + dy, x + dx)
                if p in black and p not in points:
                    points.add(p)
                    pending.append(p)
        seen.update(points)
        ys, xs = zip(*points)
        yield (*key, len(points), min(ys), min(xs), max(ys) + 1, max(xs) + 1, perimeter), points


def group(values):
    return "group " + " ".join(map(str, values)) + "\n"


SHAPES = [
    ["###", "#.#", "###"],
    ["##", "##"],
    ["#.#.#", "#####", "..#.."],
    ["....", "...."],
    ["..#..", ".##.#", "....#"],
]


CORNERS = [
    ["#.", ".#"],
    ["#..", "..#"],
    ["#.#.#.#", "#######"],
    ["..##", "##..", "...#"],
]


BRIDGES = [
    ["#...#", "#####", "#...#", "#####", "....."],
    ["..#..#", "#.#..#", "###..#", "......"],
    ["#...#", "#.#.#", ".#.#.", "#...#"],
]


SCRATCH = ["#...#", "#.#..", "#..#.", "#....", "##...", ".#..."]


def replies(rows, rule):
    closed = [[] for _ in range(len(rows) + 1)]
    area, perimeter, count = 0, 0, 0
    for v, _ in components(rows, rule):
        closed[v[5]].append(group(v))
        area += v[2]
        perimeter += v[7]
        count += 1
    result = ["".join(groups) + f"row {y} {len(groups)}\n"
              for y, groups in enumerate(closed[:-1])]
    result.append("".join(closed[-1]) + f"end {count} {area} {perimeter}\n")
    return result


def whole(check, shapes, rule, cuts='-'):
    data, expected = [], []
    for rows in shapes:
        data.extend([f"{len(rows[0])} {rule} {cuts}", *rows, "end"])
        expected.extend(replies(rows, rule))
    check.expect("whole", ("\n".join(data) + "\n").encode(),
                 "".join(expected).encode(), size=len(shapes))
