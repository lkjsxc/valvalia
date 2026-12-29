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
