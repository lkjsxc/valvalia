"""Enumerate the whole legal intent tree, in a different order from the game."""
from itertools import product



def rank(item):
    path, board, *_ = item
    category = {0: 1, 1: 0}.get(board.status, 2)
    return category, -board.delivered, board.time, -board.energy(), path


def intent(board, i, order):
    if order >= 8:
        return board.neighbor(board.robots[i].at, order - 7)
    return board.actions(i)[order]


def encode(path):
    return ' '.join(''.join('0123456789ab'[x] for x in track) for track in zip(*path))


def enumerate_all(start, horizon, patterns=None):
    # Breadth first, descending pair order. No prefix sharing between equal
    # boards and no tentative cutoff based on finding a winning path.
    queue = [([], start)]
    leaves = []
    count = 0
    for depth in range(horizon):
        following = []
        for path, board in queue:
            options = [sorted(board.actions(i), reverse=True) for i in range(2)]
            for pair in product(*options):
                if patterns and any(track[depth] != '?' and int(track[depth], 12) != order
                                    for order, track in zip(pair, patterns)):
                    continue
                result, accepted = board.advance(pair)
                count += 1
                longer = path + [pair]
                if result.status or depth + 1 == horizon:
                    leaves.append((longer, result, accepted, board))
                else:
                    following.append((longer, result))
        queue = following
    return count, leaves


def witness(item):
    plan, end, mask, before = item
    a, b = [intent(before, i, action) for i, action in enumerate(plan[-1])]
    tiles = before.tiles
    return f"{encode(plan)} {mask} {a} {tiles[a]} {b} {tiles[b]} {end.record()}"


def alternatives(nodes, leaves, best):
    groups = {}
    for item in leaves:
        groups.setdefault(item[0][0], []).append(item)
    records = [f"B {nodes} {len(leaves)} {len(groups)}"]
    for pair in sorted(groups):
        group = groups[pair]
        winner = min(group, key=rank)
        ties = sum(rank(row)[:-1] == rank(winner)[:-1] for row in group)
        reason = next((i for i, (x, y) in enumerate(zip(rank(best), rank(winner)), 1)
                       if x != y), 0)
        counts = [sum(item[1].status == k for item in group) for k in range(5)]
        records.append(f"{reason} {ties} " + " ".join(map(str, counts)) + " " + witness(winner))
    return " / ".join(records)


def advice(batch):
    cases = [
        # One first move. Even the smallest exact budget needs redistribution.
        ("M 3 1 5 0 0 2 0 002 010", [], 1),
        # An early win at depth two, with a same-score tie at depth three.
        ("M 2 1 3 0 0 1 0 20 10", [], 3),
        # A pickup, step, delivery. B cannot move.
        ("M 3 1 5 0 1 2 0 020 100", [], 3),
        # Two loads can be delivered on the last tick.
        ("M 2 1 2 0 0 1 0 22 11", [], 2),
        # Delayed plate and a closed gate.
        ("M 5 1 4 0 1 3 1 05602 00001", [], 2),
        # Early collapse destroys ore. A continuing state outranks it.
        ("M 3 1 3 0 1 2 0 402 100", [], 2),
        # Exercise shared prop targets, charge transfers and the cap.
        ("M 4 1 1 0 1 2 1 0402 0100", [], 3),
        ("M 3 1 3 0 1 1 10 032 001", [], 1),
        # Search from an already loaded state, with an occupied neighbor.
        ("M 4 1 3 0 1 1 1 0200 1000", [(5, 0)], 2),
        # Multiple shortest wins. Either bot can deliver this one load.
        ("M 3 1 4 0 1 2 1 020 010", [], 3),
    ]
    counts = []
    conditional = [
        ("M 4 1 5 0 0 1 0 3002 0100", [], 2, ("??", "52")),
        ("M 4 1 5 0 0 1 0 3002 0100", [], 2, ("??", "22")),
        ("M 4 1 5 0 0 1 0 3002 0100", [], 3, ("?77", "5?2")),
        ("M 3 1 5 0 1 2 0 020 100", [], 3, ("?26", "???")),
        ("M 2 1 3 0 0 1 0 20 10", [], 3, ("56b", "00a")),
        ("M 4 1 5 0 1 2 1 0402 0001", [], 2, ("??", "b?")),
    ]
    for mission, prefix, depth, patterns in [(*row, None) for row in cases] + conditional:
        batch.start(mission)
        for pair in prefix:
            batch.tick(*pair)
        start = batch.board
        nodes, leaves = enumerate_all(start, depth, patterns)
        counts.append((nodes, len(leaves)))
        suffix = " " + " ".join(patterns) if patterns else ""
        if nodes:
            batch.add(f"H {depth} {nodes-1}{suffix}", f"I {nodes-1}")
        if not leaves:
            batch.add(f"H {depth} {nodes}{suffix}", f"N {nodes}")
            continue
        best = min(leaves, key=rank)
        batch.add(f"H {depth} {nodes}{suffix}", f"H {nodes} {len(leaves)} {witness(best)}")
        batch.add(f"B {depth} 16384{suffix}", alternatives(nodes, leaves, best))
        batch.add("S", start.record())
        batch.add("W " + encode(best[0]), best[1].record())
        batch.add(f"U {len(best[0])}", start.record())
        for pair in best[0]:
            batch.tick(*pair)
        assert batch.board.record() == best[1].record()
    batch.start(cases[0][0])
    for cmd, why in [("H 4 1", "1 number"), ("H 0 1", "1 depth"), ("H 1 16385", "2 number")]:
        batch.add(cmd, "E H " + why)
    batch.add("H 2 5 ?? a", "E H 4 length")
    batch.add("B 2 5 ?c ??", "E B 3 order")
    return counts
