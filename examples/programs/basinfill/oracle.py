"""Small independent terrain model. Coordinates are implicit in row-major ids."""


def adjacent(w, h, cell):
    r, c = divmod(cell, w)
    return [y*w+x for y, x in ((r-1, c), (r, c-1), (r, c+1), (r+1, c))
            if 0 <= x < w and 0 <= y < h]


def edges(w, h):
    return {i for i in range(w*h) if len(adjacent(w, h, i)) < 4}


def near(grid):
    h, w = len(grid), len(grid[0])
    outlets = edges(w, h)
    return "".join(f"{i} {'edge' if i in outlets else 'inside'} {adjacent(w, h, i)}\n"
                   for i in range(w*h))


def threshold(grid, extra=()):
    """Admit all cells of a given height together, then recompute reachability."""
    w, h = len(grid[0]), len(grid)
    terrain = sum(grid, [])
    drains = edges(w, h).union(extra)
    spill = {}
    for height in sorted(set(terrain)):
        reachable = {i for i in drains if terrain[i] <= height}
        todo = list(reachable)
        while todo:
            for i in adjacent(w, h, todo.pop()):
                if i not in reachable and terrain[i] <= height:
                    todo.append(i)
                    reachable.add(i)
        for i in reachable:
            spill.setdefault(i, height)
    return [spill[i] for i in range(w*h)]


def matrix(label, values, width):
    return "".join(f"{label} {values[i:i+width]}\n" for i in range(0, len(values), width))


def fill(grid, area, extra=()):
    levels = threshold(grid, extra)
    depths = [a-b for a, b in zip(levels, sum(grid, []))]
    return (matrix("spill", levels, len(grid[0])) +
            matrix("depth", depths, len(grid[0])) +
            f"volume {sum(depths)*area} deepest {depths.index(max(depths))}\n")


def escape(grid, start, extra=()):
    w, h = len(grid[0]), len(grid)
    ground = sum(grid, [])
    exits = edges(w, h).union(extra)
    if w*h <= 16:
        def paths(path):
            if path[-1] in exits:
                yield (max(ground[i] for i in path), len(path), path)
            else:
                for v in adjacent(w, h, path[-1]):
                    if v not in path:
                        yield from paths(path + [v])
        height, _, cells = min(paths([start]))
        return height, cells
    height = threshold(grid, extra)[start]
    # Build distances from all eligible goals, then descend greedily.
    dist = {i: 0 for i in exits if ground[i] <= height}
    todo = list(dist)
    for i in todo:
        for j in adjacent(w, h, i):
            if j not in dist and ground[j] <= height:
                dist[j] = dist[i] + 1
                todo.append(j)
    cells = [start]
    while cells[-1] not in exits:
        i = cells[-1]
        cells.append(min(j for j in adjacent(w, h, i) if dist.get(j) == dist[i]-1))
    return height, cells


def route(grid, name, cell, extra=(), tag="route"):
    height, cells = escape(grid, cell, extra)
    proof = "blocked" if height else "floor"
    return f"{tag} {name} {height} {len(cells)-1} {proof} {cells}\n"


def history(grid, area, commands):
    extra = set()
    w, h = len(grid[0]), len(grid)
    rim = edges(w, h)
    original = sum(sum(grid, []))
    levels = threshold(grid)
    output = fill(grid, area)
    version = 0
    for line, command in enumerate(commands, start=h+2):
        op, *args = command.split()
        cell = int(args[-2])*w + int(args[-1])
        if op == "ask":
            output += route(grid, args[0], cell, extra)
            continue
        if cell in rim:
            output += f"refused {line} edge\n"
            continue
        if op == "open" and cell in extra:
            output += f"refused {line} already\n"
            continue
        if op == "close" and cell not in extra:
            output += f"refused {line} absent\n"
            continue
        version += 1
        extra ^= {cell}
        old = levels
        levels = threshold(grid, extra)
        changed = [i for i in range(w*h) if levels[i] != old[i]]
        before, after = [(sum(x)-original)*area for x in (old, levels)]
        output += f"{op} {version} {cell} {before} {after} {changed}\n"
        output += fill(grid, area, extra)
    return output
