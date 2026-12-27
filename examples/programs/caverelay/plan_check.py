from itertools import product

from season_check import compare, decode, levels, trace


def exhaustive(line, initial=None):
    _, key, a, b, depth, _, _, x, y = line.split()
    start = trace(initial or levels()[int(key)][2], decode(a, b))[0]
    layer, count, edges = [(start, ())], 1, 0
    for tick in range(int(depth)):
        fresh, winners = {}, []
        for board, path in layer:
            for i, j in product(board.actions(0), board.actions(1)):
                if x[tick] not in ('?', format(i, 'x')) or y[tick] not in ('?', format(j, 'x')):
                    continue
                child, _ = board.advance((i, j))
                route = path + ((i, j),)
                edges += 1
                if child.status == 1:
                    winners.append((route, child.record()))
                if child.status == 0 and tick + 1 < int(depth):
                    old = fresh.get(child.record())
                    if old is None or route < old[1]:
                        fresh[child.record()] = child, route
        if winners:
            route, state = min(winners)
            orders = " ".join("".join(format(i, "x") for i in track) for track in zip(*route))
            return f"win {orders} {state}", count, edges
        count += len(fresh)
        layer = fresh.values()
    return f"none {count}", count, edges


def plans(run, root):
    commands, expected = [], []
    total = 0
    for key, d in [(11, 4), (77, 5), (66, 6)]:
        for depth in [d - 1, d]:
            commands.append(f"plan {key} - - {depth} 1024 4096 " + '?' * depth + " " + '0' * depth)
    commands += ["plan 11 - - 4 128 512 ???? ????", "plan 33 - - 4 64 512 9000 ????",
                 "plan 44 - - 4 128 512 7700 ????", "plan 22 - - 5 128 512 20000 ?????",
                 "plan 66 52 00 4 128 512 ???? ????", "plan 11 - - 5 128 512 0???? 00000"]
    for line in commands:
        result, nodes, edges = exhaustive(line)
        expected.append(result)
        total += edges
    assert all(row.startswith("win ") for row in expected[1:6:2] + expected[6:])
    assert all(row.startswith("none ") for row in expected[:6:2])
    for front, visited, outcome in [(0, 10, "cut 0"), (10, 0, "cut 0"),
                                     (1, 10, "cut 2"), (10, 1, "cut 1"),
                                     (1025, 1, "E plan 5 number"), (1, 4097, "E plan 6 number")]:
        commands.append(f"plan 11 - - 4 {front} {visited} ???? 0000")
        expected.append(outcome)
    compare(run(root, commands), expected)
    print("planner", len(commands), "answers,", total, "oracle edges")


def expansion(here, target, compiler, emit, engine, timeout, invoke):
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from season_check import SOURCE

    def encode(pairs):
        return " ".join("".join(format(i, "x") for i in col) for col in zip(*pairs)) or "- -"

    commands, expected = [], []
    for key, a, b in [(11, "-", "-"), (33, "9", "5"), (44, "77", "52")]:
        state = trace(levels()[key][2], decode(a, b))[0]
        pairs = sorted(product(state.actions(0), state.actions(1)))
        for limit in [144, 0, 1, len(pairs)-1, len(pairs)]:
            commands.append(f"expand {key} {a} {b} {limit}")
            expected.append(f"page {encode(pairs[:limit])} rest {encode(pairs[limit:])}")
    commands += ["expand 11 - - 145", "expand 11 5226 0000 1"]
    expected += ["E expand 4 number", "E expand 2 terminal"]
    with TemporaryDirectory(dir=target) as tmp:
        root = Path(tmp)
        (root / "pack").write_text(SOURCE)
        compare(invoke(root, commands), expected)
    print("15 ordered expansions, exhaustion and 2 refusals")
