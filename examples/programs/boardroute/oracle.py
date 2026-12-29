"""Independent small-grid reference. Only the fixture driver imports this file."""


def require(ok, why):
    if not ok:
        raise ValueError(why)


def number(s):
    require(0 < len(s) <= 4 and s.isascii() and s.isdecimal(), "number")
    return int(s)


class Board:
    def __init__(self, a, b):
        layers = []
        for raw in (a, b):
            rows = []
            for s in raw.split("/") if raw != "~" else []:
                require(len(rows) < 16 and len(s) <= 16, "size")
                row = "" if s == "-" else s
                require(set(row) <= set(".#"), "tile")
                rows.append(row)
            layers.append(rows)
        self.h = len(layers[0])
        require(self.h and self.h == len(layers[1]), "height")
        self.w = max(len(row) for rows in layers for row in rows)
        require(self.w, "width")
        require(self.w * self.h <= 64, "size")
        self.cells = "".join(s.ljust(self.w, ".") for rows in layers for s in rows)

    def draw(self):
        rows = [self.cells[i:i+self.w] for i in range(0, len(self.cells), self.w)]
        return f"{self.w}x{self.h} " + "/".join(rows[:self.h]) + " " + "/".join(rows[self.h:])


def solve(line):
    require(len(line) <= 4096, "length")
    f = line.split()
    require(len(f) >= 3, "syntax")
    b = Board(f[1], f[2])
    if f[0] == "board" and len(f) == 3:
        return b.draw()
    if f[0] == "cell" and len(f) == 6:
        z, y, x = map(number, f[3:])
        require(z < 2 and y < b.h and x < b.w, "outside")
        i = z*b.w*b.h + y*b.w + x
        return f"{i} {b.cells[i]}"
    if len(f) >= 4 and f[0] not in ("cell", "board"):
        b.nets = []
        b.pads = {}
        for i, entry in enumerate(f[3].split(",")):
            require(i < 8, "nets")
            fields = entry.split(":")
            require(len(fields) == 3, "net")
            name = fields[0]
            require(name.isalnum() and name.isascii() and len(name) <= 8, "name")
            require(all(n[0] != name for n in b.nets), "duplicate")
            pads = []
            for s in fields[1:]:
                x = number(s)
                require(x < len(b.cells), "outside")
                require(b.cells[x] == ".", "blocked")
                require(x not in b.pads, "shared")
                b.pads[x] = name
                pads.append(x)
            b.nets.append((name, *pads))
        if f[0] == "pads" and len(f) == 4:
            return " ".join(f"{n}:{a}>{d}" for n, a, d in b.nets)
        return command(b, f[0], f[4:])
    raise ValueError("syntax")


def command(b, mode, args):
    if mode == "workers":
        return worker_history(b, args)
    if mode == "track":
        require(len(args) == len(b.nets), "count")
        used = set()
        rendered = []
        for (name, a, d), raw in zip(b.nets, args):
            path = list(map(number, raw.split(",")))
            require(len(path) <= len(b.cells), "length")
            for i, x in enumerate(path):
                require(x < len(b.cells), f"outside@{i}")
                require(i or x == a, "source@0")
                require(not i or x in neighbors(b, path[i-1]), f"move@{i}")
                require(x not in used and b.cells[x] == "." and
                        b.pads.get(x, name) == name, f"busy@{i}")
                used.add(x)
            require(path[-1] == d, f"destination@{len(path)}")
            rendered.append(show(b, path))
        return " ".join(rendered)
    if mode == "find" and not args:
        return show(b, shortest(b, 0, {}))
    if mode == "explain" and not args:
        return report(b, 0, {}, shortest(b, 0, {}))
    if mode == "route" and not args:
        return serial(b)[0]
    if mode == "edit":
        return history(b, args, mode)
    if mode == "reuse":
        return history(b, args, mode)
    if mode == "propose" and not args:
        return speculate(b)
    if mode == "recover" and len(args) == 2:
        fault, batch = args
        reason = {"pad": "list", "reopen": "instance", "detour": "order", "tie": "order"}
        reason.update(dict.fromkeys("source move end cost vias report".split(), "content"))
        old = f"0:{b.cells}:{serial(b)[0]}"
        b.cells = change(b, batch)
        new = f"{int(fault != 'reopen')}:{b.cells}:{serial(b)[0]}"
        if fault == "reopen":
            old = new
        return f"!{reason.get(fault, fault)}:{old};retry:{new}"
    raise ValueError("syntax")


def answer(line):
    try:
        return solve(line)
    except ValueError as e:
        return "error " + str(e)


def neighbors(b, x):
    z, offset = divmod(x, b.h*b.w)
    y, col = divmod(offset, b.w)
    for l, r, c in ((z,y-1,col), (z,y+1,col), (z,y,col-1), (z,y,col+1), (1-z,y,col)):
        if 0 <= r < b.h and 0 <= c < b.w:
            yield (l*b.h+r)*b.w+c


def show(b, p):
    if not p:
        return "none"
    tail = "".join(("v" if abs(x-y) == b.w*b.h else "-") + str(y)
                   for x, y in zip(p, p[1:]))
    via = tail.count("v")
    return f"{len(p)-1+2*via}/{via}:{p[0]}{tail}"


def free_cells(b, name, copper):
    return {i for i, c in enumerate(b.cells)
            if c == "." and i not in copper and b.pads.get(i, name) == name}


def shortest(b, i, copper):
    name, start, end = b.nets[i]
    free = free_cells(b, name, copper)
    edges = {x: set(neighbors(b, x)) & free for x in free}

    def extend(prefix, y):
        cost, vias, path = prefix
        via = abs(path[-1]-y) == b.w*b.h
        return cost+1+2*via, vias+via, path+(y,)

    root = (0, 0, (start,))
    if len(b.cells) <= 8:
        def enumerate_paths(label):
            x = label[2][-1]
            if x == end:
                yield label
            else:
                for y in edges[x] - set(label[2]):
                    yield from enumerate_paths(extend(label, y))
        result = min(enumerate_paths(root), default=None)
    else:
        best = {start: root}
        for _ in range(len(free)-1):
            old = best.copy()
            for x, label in old.items():
                for y in edges[x]:
                    nxt = extend(label, y)
                    if y not in best or nxt < best[y]:
                        best[y] = nxt
            if best == old:
                break
        result = best.get(end)
    return result[2] if result else ()


def report(b, i, copper, path):
    if path:
        return show(b, path)
    name, a, d = b.nets[i]
    free = free_cells(b, name, copper)
    reach = {a}
    while True:
        adjacent = {y for x in reach for y in neighbors(b, x)} - reach
        more = adjacent & free
        if not more:
            break
        reach |= more
    assert d not in reach and not adjacent & free

    def reason(x):
        if b.cells[x] == "#":
            return "#"
        if x in b.pads:
            return "p" + b.pads[x]
        return "t" + copper[x]

    seen = ",".join(map(str, sorted(reach)))
    boundary = ",".join(f"{x}={reason(x)}" for x in sorted(adjacent))
    return f"no[{seen}]({boundary})"


def serial(b):
    copper = {}
    answers, paths = [], []
    for i, (name, a, d) in enumerate(b.nets):
        p = shortest(b, i, copper)
        paths.append(p)
        answers.append(name + "=" + report(b, i, copper, p))
        if p:
            assert (p[0], p[-1]) == (a, d)
            assert len(set(p)) == len(p) and set(p) <= free_cells(b, name, copper)
            assert all(y in neighbors(b, x) for x, y in zip(p, p[1:]))
            copper.update(dict.fromkeys(p, name))
    keys = {n[0]: str(i+1) for i, n in enumerate(b.nets)}
    occupied = "".join(keys.get(copper.get(x), "0") for x in range(len(b.cells)))
    return " ".join(answers) + "|" + occupied, paths


def change(b, batch):
    updates = {}
    for i, atom in enumerate(batch.split(",")):
        try:
            require(i < 16, "edits")
            require(len(atom) > 1 and atom[0] in "+-", "edit")
            x = number(atom[1:])
            require(x < len(b.cells), "outside")
            require(x not in b.pads, "pad")
            require(x not in updates, "repeat")
            updates[x] = "#" if atom[0] == "+" else "."
        except ValueError as e:
            raise ValueError(f"{e}@{i}") from e
    return "".join(updates.get(i, c) for i, c in enumerate(b.cells))


def history(b, batches, mode):
    require(len(batches) <= 8, "batches")
    revision = 0
    text = f"0:{b.cells}:{serial(b)[0]}"
    for batch in batches:
        text += ";"
        try:
            b.cells = change(b, batch)
            revision += 1
        except ValueError as e:
            text += f"!{e}:"
        text += f"{revision}:{b.cells}:{serial(b)[0]}"
    return text


def speculate(b):
    result, paths = serial(b)
    redo = 0
    copper = {}
    claims = []
    for i, (name, _, _) in enumerate(b.nets):
        p = shortest(b, i, {})
        conflicts = "".join(f"!{x}={copper[x]}" for x in p if x in copper)
        if not p and i:
            conflicts = "!refresh"
        redo += bool(conflicts)
        claims.append(name + "=" + show(b, p) + conflicts)
        copper.update(dict.fromkeys(paths[i], name))
    return " ".join(claims) + f" redo={redo} " + result


def profile(line):
    _, a, lower, nets, batch = line.split()
    b = Board(a, lower)
    b.nets = [(n, int(x), int(y)) for n, x, y in (s.split(":") for s in nets.split(","))]
    b.pads = {p: n for n, x, y in b.nets for p in (x, y)}
    old = b.cells
    _, paths = serial(b)
    header = 6 + sum(len(n) + 4 for n, _, _ in b.nets)
    cache = header + 2 + 2*len(old)
    prior = {}
    for i, p in enumerate(paths):
        cache += 6 + (len(p) if p else len(report(b, i, prior, ())))
        prior.update(dict.fromkeys(p, b.nets[i][0]))
    b.cells = change(b, batch)
    text, winning = serial(b)
    messages = header
    redone = searches = 0
    previous, current = set(), set()
    for i, p in enumerate(paths):
        proposal = shortest(b, i, {})
        messages += 9 + (len(proposal) if proposal else len(report(b, i, {}, ())))
        redone += bool((not proposal and i) or current.intersection(proposal))
        opened = any((old[x] == "#" or x in previous) and c == "." and
                     x not in current for x, c in enumerate(b.cells))
        searches += bool(not p or opened or current.intersection(p) or
                         any(b.cells[x] == "#" for x in p))
        previous.update(p)
        current.update(winning[i])
    return [len(paths), searches, redone, cache, messages], text


def worker_history(b, args):
    require(2 <= len(args) <= 10, "batches")
    width = number(args[0])
    require(width in (1, 2, 4), "slots")
    require(args[1] in ("forward", "reverse"), "order")
    totals = [[0, 0, 0] for _ in range(width)]
    revision = 0

    def describe():
        counters = ",".join("/".join(map(str, item)) for item in totals)
        return f"{revision}:{b.cells}:{serial(b)[0]}@{counters}~{conflicts(b)}"

    def step(old):
        # Always recompute, including successful proposals which the tested
        # implementation is expected to retain across monotone restrictions.
        for row in totals:
            row[0] += 1
        clear = any(x == "#" and y == "." for x, y in zip(old, b.cells))
        for i in range(len(b.nets)):
            current = shortest(b, i, {})
            b.cells, new = old, b.cells
            previous = shortest(b, i, {}) if old else ()
            b.cells = new
            retained = previous and not clear and all(new[x] == "." for x in previous)
            if retained:
                assert previous == current
            totals[i % width][2 if retained else 1] += 1

    step("")
    text = describe()
    for token in args[2:]:
        text += ";"
        if token.startswith("fault:"):
            reason = token[6:]
            if reason == "content":
                path = shortest(b, min(len(b.nets), width) - 1 if args[1] == "reverse" else 0, {})
                reason = "cache" if path else "content"
            text += f"!{reason}:"
        else:
            reopen = token.startswith("open:")
            old = b.cells
            try:
                b.cells = change(b, token.removeprefix("open:"))
            except ValueError as e:
                if reopen:
                    raise
                text += f"!{e}:"
            else:
                if reopen:
                    totals = [[0, 0, 0] for _ in range(width)]
                    revision = 0
                    text += "!instance:retry:"
                    step("")
                else:
                    revision += 1
                    step(old)
        text += describe()
    return text


def conflicts(b):
    claims = {}
    raw = []
    _, settled = serial(b)
    owners = {x: b.nets[i][0] for i, p in enumerate(settled) for x in p}
    for i, (name, _, _) in enumerate(b.nets):
        p = shortest(b, i, {})
        raw.append(name + "=" + report(b, i, {}, p))
        for step, x in enumerate(p):
            via = any(abs(j-step) == 1 and abs(x-y) == b.w*b.h for j, y in enumerate(p))
            claims.setdefault(x, []).append(f"{name}@{step}" + ("v" if via else ""))
    cells = [f"{x}[{','.join(names)}]={owners.get(x, '.')}"
             for x, names in sorted(claims.items()) if len(names) > 1]
    return " ".join(raw) + "~" + "/".join(cells)
