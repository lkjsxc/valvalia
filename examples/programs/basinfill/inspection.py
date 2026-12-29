"""Expected strip deliveries, component barriers and alternative first outlets."""
import oracle
import strips


def details(grid, opened, cell):
    w, h = len(grid[0]), len(grid)
    ground = sum(grid, [])
    spill, path = oracle.escape(grid, cell, opened)
    exits = opened | oracle.edges(w, h)

    # Increment a distance shell at a time. Stop expanding at any outlet.
    def reach(height):
        boundary = {cell}
        distances = {}
        d = 0
        while boundary:
            distances.update(dict.fromkeys(boundary, d))
            boundary = {n for i in boundary - exits for n in oracle.adjacent(w, h, i)
                        if n not in distances and ground[n] <= height}
            d += 1
        return distances

    distance = reach(spill)
    ids = sorted(exits.intersection(distance))
    steps = [distance[i] for i in ids]
    minimum = min(steps)
    assert minimum == len(path) - 1
    text = f"choices {path[-1]} {steps.count(minimum)} {ids} {steps}\n"
    if spill == 0:
        return text + "barrier floor\n"
    inside = set(reach(spill - 1)) if ground[cell] < spill else set()
    assert not inside & exits
    wall = ({n for i in inside for n in oracle.adjacent(w, h, i)} - inside if inside else {cell})
    assert min(ground[n] for n in wall) == spill
    crossing = next(i for i in path if i in wall)
    return text + f"barrier {spill-1} {len(inside)} {crossing} {sorted(wall)}\n"


def solve(grid, area, slots, levels, opened, edit):
    z = sum(grid, [])
    trace = ""
    delivery = []
    number = 0
    while True:
        old = levels
        levels, sends = strips.step(grid, slots, opened, old, delivery)
        for j, batch in enumerate(sends):
            lo, hi, group = strips.inside(grid, slots, j)
            inbox = [(a, b, c) for a, b, c in delivery if b in group]
            for a, b, c in inbox:
                trace += (f"receive {edit} {number} {j} {a} {b} {c} {max(c, z[b])} "
                          f"{old[b]} {levels[b]}\n")
            direct = {b for _, b, c in inbox if max(c, z[b]) < old[b]}
            lowered = sum(levels[i] < old[i] for i in group)
            trace += f"work {edit} {number} {j} {len(inbox)} {len(direct)} {lowered} {len(batch)}\n"
        trace += f"round {edit} {number} {list(map(len, sends))}\n"
        number += 1
        delivery = sum(sends, [])
        if not delivery:
            break
    assert levels == oracle.threshold(grid, opened)
    depth = [v-b for v, b in zip(levels, z)]
    for j in range(slots):
        lo, hi, group = strips.inside(grid, slots, j)
        volume = area * sum(depth[i] for i in group)
        best = max(group, key=depth.__getitem__)
        trace += f"part {edit} {j} {lo} {hi} {volume} {depth[best]} {best}\n"
    return levels, trace


def expected(grid, area, slots, commands):
    w, h = len(grid[0]), len(grid)
    opened = set()
    levels, text = solve(grid, area, slots, [256]*(w*h), opened, 0)
    asks = [int(a[2])*w + int(a[3]) for a in map(str.split, commands) if a[0] == "ask"]
    for line in oracle.history(grid, area, commands).splitlines(keepends=True):
        if line.startswith(("open ", "close ")):
            op, edit, cell, *_ = line.split()
            opened ^= {int(cell)}
            if op == "close":
                levels = [256]*(w*h)
            levels, trace = solve(grid, area, slots, levels, opened, int(edit))
            text += trace
        text += line
        if line.startswith("route "):
            text += details(grid, opened, asks.pop(0))
    assert not asks
    return text


def cases(request, fixtures):
    grid = [[9]*7, [9, 8, 3, 6, 0, 6, 9], [9, 0, 1, 8, 8, 1, 9], [9]*7]
    cmds = ["ask pit 2 1", "open 1 4", "ask pit 2 1", "close 1 4", "ask left 0 0"]
    output = expected(grid, 4, 2, cmds)
    assert "volume 196 deepest 11\n" in output and "open 1 11 196 76 " in output
    yield (fixtures / "inspect.txt").read_text().strip(), output, False
    # Two offers improve the same cell of a single-column strip.
    grid = [[9, 0, 9, 0, 9], [9, 1, 0, 3, 9], [9]*5]
    cmds = ["ask pit 1 2", "open 1 2", "ask pit 1 2"]
    output = expected(grid, 1, 4, cmds)
    assert "work 0 1 2 6 1 1 2\n" in output and "barrier floor" in output
    yield strips.request_for(request, "inspect", grid, 4, cmds), output, False
    grid = strips.winding()
    cmds = ["ask turn 1 2"]
    output = expected(grid, 1, 2, cmds)
    yield strips.request_for(request, "inspect", grid, 2, cmds), output, False
