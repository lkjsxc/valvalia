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


def convergence(grid, slots, opened, old, version):
    log = ""
    inbox = []
    number = 0
    while True:
        old, sends = step(grid, slots, opened, old, inbox)
        log += f"round {version} {number} {list(map(len, sends))}\n"
        number += 1
        inbox = sum(sends, [])
        if not inbox:
            assert old == oracle.threshold(grid, opened)
            return log, old


def history(grid, area, slots, commands):
    w, h = len(grid[0]), len(grid)
    opened = set()
    levels = [256]*(w*h)
    logs = []
    first, levels = convergence(grid, slots, opened, levels, 0)
    for cmd in commands:
        op, *args = cmd.split()
        cell = int(args[-2])*w + int(args[-1])
        if op == "ask" or cell in oracle.edges(w, h) or (op == "close") != (cell in opened):
            continue
        opened ^= {cell}
        if op == "close":
            levels = [256]*(w*h)
        log, levels = convergence(grid, slots, opened, levels, len(logs)+1)
        logs.append(log)
    out = first
    for line in oracle.history(grid, area, commands).splitlines(keepends=True):
        if line.startswith(("open ", "close ")):
            out += logs.pop(0)
        out += line
    assert not logs
    return out


def rounds(request):
    grid = winding()
    commands = ["ask turn 1 2", "open 2 2", "ask turn 1 2", "close 2 2", "ask turn 1 2"]
    for k in range(1, 5):
        expected = history(grid, 4, k, commands)
        if k == 2:
            assert "[8, 9, 10, 16, 22, 21, 20, 19, 18]" in expected
        yield request_for(request, "rounds", grid, k, commands, 4), expected, False
    grid = [[255]*3, [255, 0, 255], [255]*3]
    yield request_for(request, "rounds", grid, 3, commands=[]), history(grid, 1, 3, []), False


def audits(request):
    grid = [[9]*6, [9, 1, 1, 1, 1, 9], [9]*6]
    commands = ["open 1 2", "close 1 2", "ask after 1 3"] * 2
    expected = history(grid, 4, 2, commands)
    kinds = ("incomplete repeat edit round unfinished sender coverage "
             "late origin direction coordinate cost duplicate missing")
    expected = "".join(f"reject 0 {k}\n" for k in kinds.split()) + expected
    for edit in range(1, 5):
        # The first initial cheapest offer is top row at nine. After
        # opening the center-left border, its one crosses to center-right.
        prev = "8 9 1" if edit % 2 == 0 else "2 3 9"
        before = f"round {edit} 0 "
        evidence = f"replay {edit-1} {prev}\nreject {edit} stale\n"
        expected = expected.replace(before, evidence + before)
    yield request_for(request, "audit", grid, 2, commands, 4), expected, False


def explanations(grid, k, area, commands, request):
    w = len(grid[0])
    z = sum(grid, [])
    extra = set()
    watch = None
    reports = []

    def cuts(path):
        return [j*w//k for a, b in zip(path, path[1:]) for j in range(1, k)
                if (a % w < j*w//k) != (b % w < j*w//k)]

    for cmd in commands:
        op, *args = cmd.split()
        i = int(args[-2])*w + int(args[-1])
        if op == "ask":
            watch = args[0], i
            continue
        new = extra ^ {i}
        old_h = oracle.threshold(grid, extra)
        new_h = oracle.threshold(grid, new)
        text = ""
        if watch:
            name, cell = watch
            text += oracle.route(grid, name, cell, extra, "before")
            text += oracle.route(grid, name, cell, new, "after")
            h1, p1 = oracle.escape(grid, cell, extra)
            h2, p2 = oracle.escape(grid, cell, new)
            impact = next((kind for kind, changed in [
                ("spill", h1 != h2), ("steps", len(p1) != len(p2)), ("order", p1 != p2)
            ] if changed), "same")
            text += f"impact {impact} cuts {cuts(p1)} {cuts(p2)}\n"
        savings = [(a-b)*area for a, b in zip(old_h, new_h)]
        for j, saved in enumerate(savings):
            if saved:
                text += f"change {j} {old_h[j]-z[j]} {new_h[j]-z[j]} {saved}\n"
        largest = max(range(len(z)), key=lambda j: abs(savings[j])) if any(savings) else "none"
        text += f"saved {sum(savings)} largest {largest}\n"
        reports.append(text)
        extra = new
    expected = ""
    for line in history(grid, area, k, commands).splitlines(keepends=True):
        expected += line
        if line.startswith(("open ", "close ")):
            expected += reports.pop(0)
    return request_for(request, "explain", grid, k, commands, area), expected, False


def evidence(request):
    remote = [[9]*11, [9]+[0]*9+[9], [9]*11]
    case = explanations(remote, 4, 4, ["ask west 1 1", "open 1 9", "close 1 9"], request)
    assert "round 1 3 " in case[1] and "saved 324 largest 12" in case[1]
    yield case
    flat = [[1]*5 for _ in range(5)]
    case = explanations(flat, 2, 1, ["ask pit 2 2", "open 2 3", "close 2 3"], request)
    assert "impact steps" in case[1] and "saved 0 largest none" in case[1]
    yield case
    yield explanations(winding(), 2, 1, ["ask turn 1 2", "open 1 4", "close 1 4"], request)
