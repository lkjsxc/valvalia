"""Strip oracle by repeated unprioritized sweeps over global coordinates."""
import oracle


def inside(grid, k, j):
    w, h = len(grid[0]), len(grid)
    lo, hi = j*w//k, (j+1)*w//k
    return lo, hi, [r*w+c for r in range(h) for c in range(lo, hi)]


def step(grid, k, opened, old, updates):
    w, h = len(grid[0]), len(grid)
    z = sum(grid, [])
    levels = old.copy()
    outlets = oracle.edges(w, h) | opened
    for i in outlets:
        levels[i] = z[i]
    for _, dst, cost in updates:
        levels[dst] = min(levels[dst], max(z[dst], cost))
    sends = []
    for j in range(k):
        lo, hi, group = inside(grid, k, j)
        while True:
            changed = False
            for i in group:
                for n in oracle.adjacent(w, h, i):
                    if lo <= n % w < hi and max(z[i], levels[n]) < levels[i]:
                        levels[i] = max(z[i], levels[n])
                        changed = True
            if not changed:
                break
        batch = []
        for i in group:
            for n in oracle.adjacent(w, h, i):
                if not lo <= n % w < hi and levels[i] < old[i]:
                    batch.append((i, n, levels[i]))
        sends.append(batch)
    return levels, sends


def tile(grid, slots, edits):
    result = ""
    w, h = len(grid[0]), len(grid)
    previous = [256]*(w*h)
    opened = set()
    for version, cmd in enumerate([None, *edits]):
        if cmd:
            op, y, x = cmd.split()
            opened ^= {int(y)*w + int(x)}
            if op == "close":
                previous = [256]*(w*h)
        previous, sends = step(grid, slots, opened, previous, [])
        for j, batch in enumerate(sends):
            lo, hi, group = inside(grid, slots, j)
            result += f"tile {version} {j} {lo} {hi}\n"
            for r in range(h):
                result += f"local {grid[r][lo:hi]} {previous[r*w+lo:r*w+hi]}\n"
            for src, dst, cost in batch:
                result += f"send {src} {dst} {cost}\n"
    return result


def winding():
    # Route from (1,2) exits at (3,0) after crossing the central cut twice.
    return [[9]*6, [9, 9, 1, 1, 1, 9], [9, 9, 9, 9, 1, 9],
            [1, 1, 1, 1, 1, 9], [9]*6]


def request_for(request, mode, grid, slots, commands, area=1):
    header, rows = request(mode, grid, area, commands).split("\n", 1)
    return f"{header} {slots}\n{rows}"


def tiles(request):
    for grid, slots in [(winding(), 2), ([[8]*3, [9, 0, 5], [6]*3], 3),
                        ([[7], [0], [8]], 1)]:
        edits = ["open 1 1", "close 1 1"] if slots > 1 else []
        yield request_for(request, "tiles", grid, slots, edits), tile(grid, slots, edits), False
    yield "tiles 2 2 1 3", "error 1 5 slots\n", False
