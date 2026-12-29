"""Independent small-grid reference. Only the fixture driver imports this file."""


def require(ok, why):
    if not ok:
        raise ValueError(why)


def number(s):
    require(0 < len(s) <= 4 and s.isascii() and s.isdecimal(), "number")
    return int(s)


class Board:
    def __init__(self, a, b):
        layers = []
        for raw in (a, b):
            rows = []
            for s in raw.split("/") if raw != "~" else []:
                require(len(rows) < 16 and len(s) <= 16, "size")
                row = "" if s == "-" else s
                require(set(row) <= set(".#"), "tile")
                rows.append(row)
            layers.append(rows)
        self.h = len(layers[0])
        require(self.h and self.h == len(layers[1]), "height")
        self.w = max(len(row) for rows in layers for row in rows)
        require(self.w, "width")
        require(self.w * self.h <= 64, "size")
        self.cells = "".join(s.ljust(self.w, ".") for rows in layers for s in rows)

    def draw(self):
        rows = [self.cells[i:i+self.w] for i in range(0, len(self.cells), self.w)]
        return f"{self.w}x{self.h} " + "/".join(rows[:self.h]) + " " + "/".join(rows[self.h:])


def solve(line):
    require(len(line) <= 4096, "length")
    f = line.split()
    require(len(f) >= 3, "syntax")
    b = Board(f[1], f[2])
    if f[0] == "board" and len(f) == 3:
        return b.draw()
    if f[0] == "cell" and len(f) == 6:
        z, y, x = map(number, f[3:])
        require(z < 2 and y < b.h and x < b.w, "outside")
        i = z*b.w*b.h + y*b.w + x
        return f"{i} {b.cells[i]}"
    raise ValueError("syntax")


def answer(line):
    try:
        return solve(line)
    except ValueError as e:
        return "error " + str(e)
