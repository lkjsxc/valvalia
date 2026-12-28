"""Independent file/rank board. Each child owns a fresh dictionary."""
from dataclasses import dataclass
from itertools import product

SQUARES = list(product(range(8), repeat=2))
KING = set(product((-1, 0, 1), repeat=2)) - {(0, 0)}
KNIGHT = {(x, y) for x, y in product(range(-2, 3), repeat=2) if abs(x * y) == 2}


def name(sq):
    x, y = sq
    return "abcdefgh"[x] + str(y + 1)


def square(text):
    return ord(text[0]) - 97, int(text[1]) - 1


@dataclass
class Position:
    cells: dict
    white: bool
    rights: str
    target: str
    half: int
    full: int

    @classmethod
    def parse(cls, text):
        rows, side, rights, ep, half, full = text.split()
        board = {}
        for y, rank in enumerate(reversed(rows.split("/"))):
            x = 0
            for c in rank:
                if c.isdigit():
                    x += int(c)
                else:
                    board[x, y] = c
                    x += 1
            assert x == 8
        return cls(board, side == "w", rights.strip("-"), ep, int(half), int(full))

    def controlled(self, src):
        piece = self.cells[src]
        kind = piece.lower()
        side = 1 if piece.isupper() else -1
        vectors = {"p": [(-1, side), (1, side)], "n": KNIGHT, "k": KING,
                   "q": KING, "r": [d for d in KING if 0 in d],
                   "b": [d for d in KING if 0 not in d]}
        for dx, dy in vectors[kind]:
            x, y = src
            while True:
                x, y = x + dx, y + dy
                if not (0 <= x < 8 and 0 <= y < 8):
                    break
                yield x, y
                if kind in "pnk" or (x, y) in self.cells:
                    break

    def attacks(self, white):
        return {dst for src, p in self.cells.items() if p.isupper() == white
                for dst in self.controlled(src)}

    def targets(self, src, piece):
        if piece.lower() == "p":
            x, y = src
            dy = 1 if self.white else -1
            if 0 <= y + dy < 8 and (x, y + dy) not in self.cells:
                yield x, y + dy
                if y == (1 if self.white else 6) and (x, y + 2 * dy) not in self.cells:
                    yield x, y + 2 * dy
        for dst in self.controlled(src):
            other = self.cells.get(dst)
            if other:
                if other.lower() != "k" and other.isupper() != self.white:
                    yield dst
            elif piece.lower() != "p":
                yield dst

    def candidates(self):
        for src, piece in self.cells.items():
            if piece.isupper() == self.white:
                for dst in self.targets(src, piece):
                    yield name(src) + name(dst)
