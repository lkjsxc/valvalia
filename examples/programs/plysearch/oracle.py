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
            elif piece.lower() == "p" and name(dst) == self.target:
                if self.cells.get((dst[0], src[1])) == ("p" if self.white else "P"):
                    yield dst
            elif piece.lower() != "p":
                yield dst

    def candidates(self):
        for src, piece in self.cells.items():
            if piece.isupper() == self.white:
                for dst in self.targets(src, piece):
                    if piece.lower() == "p" and dst[1] in (0, 7):
                        for suffix in "bnqr":
                            yield name(src) + name(dst) + suffix
                    else:
                        yield name(src) + name(dst)

    def fen(self):
        ranks = []
        for y in reversed(range(8)):
            line = ""
            space = 0
            for x in range(8):
                if (x, y) in self.cells:
                    line += (str(space) if space else "") + self.cells[x, y]
                    space = 0
                else:
                    space += 1
            ranks.append(line + (str(space) if space else ""))
        return " ".join(("/".join(ranks), "w" if self.white else "b", self.rights or "-",
                         self.target, str(self.half), str(self.full)))

    def child(self, move):
        src, dst = square(move[:2]), square(move[2:4])
        a = self.cells.copy()
        p = a.pop(src)
        pawn = p.lower() == "p"
        ep = "-"
        half = 0 if pawn or dst in a else self.half + 1
        if pawn and src[0] != dst[0] and dst not in a:
            del a[dst[0], src[1]]
        if pawn and abs(src[1] - dst[1]) == 2:
            ep = name((src[0], (src[1] + dst[1]) // 2))
        rights = self.rights
        if p.lower() == "k":
            rights = "".join(c for c in rights if c.isupper() != self.white)
            if abs(src[0] - dst[0]) == 2:
                king_side = dst[0] > src[0]
                a[5 if king_side else 3, src[1]] = a.pop((7 if king_side else 0, src[1]))
        for sq, flag in zip(["a1", "h1", "a8", "h8"], "QKqk"):
            if sq in (move[:2], move[2:4]):
                rights = rights.replace(flag, "")
        if len(move) == 5:
            p = move[4].upper() if self.white else move[4]
        a[dst] = p
        return Position(a, not self.white, rights, ep, half, self.full + int(not self.white))

    def checked(self, white):
        king = "K" if white else "k"
        pos = next(sq for sq, piece in self.cells.items() if piece == king)
        return any(pos in self.controlled(src) for src, p in self.cells.items()
                   if p.isupper() != white)

    def castles(self):
        y = 0 if self.white else 7
        if self.cells.get((4, y)) != ("K" if self.white else "k") or self.checked(self.white):
            return
        for flag, end, corner, crossing in [("Q", 2, 0, 3), ("K", 6, 7, 5)]:
            if (flag if self.white else flag.lower()) not in self.rights:
                continue
            if self.cells.get((corner, y)) != ("R" if self.white else "r"):
                continue
            if any((x, y) in self.cells for x in range(min(4, corner) + 1, max(4, corner))):
                continue
            src = name((4, y))
            if not self.child(src + name((crossing, y))).checked(self.white):
                yield src + name((end, y))

    def legal(self):
        moves = list(self.candidates()) + list(self.castles())
        return sorted(m for m in moves if not self.child(m).checked(self.white))


def count(b, depth):
    if depth == 0:
        return 1
    if depth == 1:
        return len(b.legal())
    return sum(count(b.child(m), depth - 1) for m in b.legal())


def divide(b, depth):
    branches = {m: count(b.child(m), depth - 1) for m in b.legal()} if depth else {}
    total = sum(branches.values()) if depth else 1
    return "".join(f"{m} {n}\n" for m, n in branches.items()) + f"total {total}\n"

VALUES = dict(zip("pnbrqk", [100, 320, 330, 500, 900, 0]))


def material(b):
    return sum(VALUES[p.lower()] * (1 if p.isupper() == b.white else -1)
               for p in b.cells.values())


def search(b, depth):
    moves = b.legal()
    if not moves:
        return (-100000 if b.checked(b.white) else 0), [], 1
    if depth == 0:
        return material(b), [], 1
    best, line, nodes = -100001, [], 1
    for move in moves:
        score, rest, n = search(b.child(move), depth - 1)
        nodes += n
        if -score > best:
            best, line = -score, [move] + rest
    return best, line, nodes


def report(b, depth):
    score, moves, _ = search(b, depth)
    best = moves[0] if moves else "-"
    return f"depth {depth} best {best} score {score} line" + "".join(" " + m for m in moves)


def replay(b, row):
    fields = row.split()
    depth, score = int(fields[1]), int(fields[5])
    moves = fields[7:]
    assert len(moves) <= depth and fields[3] == (moves[0] if moves else "-")
    for step in moves:
        assert step in b.legal(), (step, b.fen())
        b = b.child(step)
    assert len(moves) == depth or not b.legal()
    assert score == (-1)**len(moves) * search(b, 0)[0]


def delivery_log(script):
    """Predict from the command stream. Held work captures a position copy."""
    current, next_depth, cancelled = 1, 1, False
    held = []
    for command in script.splitlines():
        op, _, arg = command.partition(" ")
        if op == "position":
            current += 1
            next_depth, cancelled = 1, False
            b = Position.parse(arg)
            yield b.fen()
        elif op == "go":
            current += 1
            next_depth, cancelled = int(arg) + 1, False
            for d in range(1, next_depth):
                yield report(b, d)
        elif op == "workers":
            if current == 1:
                yield "no rounds"
        elif op == "cancel":
            cancelled = True
            yield f"cancel {current}"
        elif op == "hold":
            if cancelled:
                yield "error 0 cancelled"
                continue
            yield f"held {len(held)} {current} {arg}"
            held.append((current, int(arg), Position.parse(b.fen())))
        elif op == "submit":
            if int(arg) >= len(held):
                yield "error 0 handle"
                continue
            ident, depth, position = held[int(arg)]
            prefix = f"discard {ident} {depth} "
            if cancelled:
                yield prefix + "cancelled"
            elif current != ident:
                yield prefix + "obsolete"
            elif depth != next_depth:
                yield prefix + ("duplicate" if depth < next_depth else "early")
            else:
                next_depth += 1
                yield f"publish {ident} {depth}"
                yield report(position, depth)
        elif op == "stats":
            # This fixture has one legal move. The held depth-one
            # child was evaluated by the same worker before cancellation.
            assert len(b.legal()) == 1
            yield "nodes 2 cutoffs 0 hits 1 collisions 0"
        else:
            raise AssertionError(op)
