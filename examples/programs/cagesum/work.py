"""Replay only the specified node budget and tie breaks on well-formed inputs."""
from functools import lru_cache
from itertools import combinations
from math import isqrt


@lru_cache(None)
def extensions(n, size, total, used):
    available = set(range(1, n + 1)) - used
    return {d for group in combinations(available, size - len(used))
            if sum(group) == total - sum(used) for d in group}


def replay(record):
    width, limit, grid, *cages = record.split()
    n, limit = int(width), int(limit)
    side = isqrt(n)
    owner = {}
    for cage in cages:
        target, members = cage.split(":")
        cells = list(map(int, members.split(",")))
        for i in cells:
            owner[i] = int(target), cells

    def unit(i):
        r, c = divmod(i, n)
        return r, c, r // side * side + c // side

    peers = [{j for j in owner if any(a == b for a, b in zip(unit(i), unit(j)))}
             for i in range(n * n)]

    def choices(board, i):
        total, cells = owner[i]
        known = frozenset(board[j] for j in cells if j in board)
        return extensions(n, len(cells), total, known) - {board[j] for j in peers[i] if j in board}

    initial = {}
    for i, char in enumerate(grid):
        if char != ".":
            if int(char) not in choices(initial, i):
                return "none 0"
            initial[i] = int(char)

    # The stack holds snapshots of all pending alternatives.
    stack, answers, nodes = [initial], [], 0
    while stack and nodes < limit and len(answers) < 2:
        board = stack.pop()
        nodes += 1
        if len(board) == len(grid):
            answers.append("".join(str(board[i]) for i in range(len(grid))))
            continue
        best = None
        for i in range(len(grid)):
            if i not in board:
                options = choices(board, i)
                if best is None or len(options) < len(best):
                    cell, best = i, options
                if len(best) <= 1:
                    break
        for d in sorted(best, reverse=True):
            stack.append({**board, cell: d})
    if len(answers) == 2:
        status = "multiple"
    elif stack:
        status = "exhausted"
    else:
        status = "unique" if answers else "none"
    return " ".join([status, str(nodes)] + answers)
