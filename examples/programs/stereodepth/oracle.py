"""Index each legal pair by both endpoints. No directional shift search."""
from dataclasses import dataclass


@dataclass
class Scene:
    w: int
    h: int
    d: int
    r: int
    margin: int
    left: list
    right: list

    def request(self, mode, *args):
        values = [mode, 42, self.w, self.h, self.d, self.r, self.margin, *args]
        for base in range(0, len(self.left), self.w):
            for image in (self.left, self.right):
                values.extend(image[base:base+self.w])
        return " ".join(map(str, values))

    def graph(self):
        endpoints = [[[] for _ in self.left] for _ in range(2)]
        for y in range(self.r, self.h-self.r):
            for a in range(self.r, self.w-self.r):
                for b in range(self.r, self.w-self.r):
                    if 0 <= a-b <= self.d:
                        i, j = y*self.w+a, y*self.w+b
                        offsets = [dy*self.w+dx for dy in range(-self.r, self.r+1)
                                   for dx in range(-self.r, self.r+1)]
                        pairs = [(self.left[i+k], self.right[j+k]) for k in offsets]
                        cost = sum(abs(x-y) for x, y in pairs)
                        endpoints[0][i].append((a-b, b, cost, pairs[0]+pairs[-1]))
                        endpoints[1][j].append((a-b, a, cost, pairs[0][::-1]+pairs[-1][::-1]))
        return [[sorted(cell) for cell in side] for side in endpoints]

    def choose(self, edges):
        order = sorted((cost, d) for d, _, cost, _ in edges)
        if not order:
            return "B"
        if len(order) > 1 and order[1][0]-order[0][0] < self.margin:
            return "A"
        return order[0][1]

    def winners(self, graph):
        return "".join(f"{s} {i%self.w} {i//self.w} {top(edges)} {self.choose(edges)}\n"
                       for s, side in zip("LR", graph) for i, edges in enumerate(side))

    def answers(self, graph):
        forward, reverse = [[self.choose(edges) for edges in side] for side in graph]
        used = set()
        for i, d in enumerate(forward):
            if isinstance(d, int):
                j = i - d
                if not isinstance(reverse[j], int):
                    forward[i] = "R"
                elif j + reverse[j] != i:
                    forward[i] = "D"
                else:
                    assert j not in used
                    used.add(j)
        return forward

    def mutual(self, graph):
        values = self.answers(graph)
        hist = [values.count(d) for d in range(self.d+1)]
        counts = [values.count(letter) for letter in "BARD"] + [sum(hist)]
        rows = [f"row {i//self.w} " + " ".join(map(str, values[i:i+self.w]))
                for i in range(0, len(values), self.w)]
        return "\n".join(rows) + "\ncounts " + " ".join(map(str, counts)) + f"\nhist {hist}\n"

    def report(self, graph):
        lines = []
        for y in range(self.h):
            for name, cells in zip("LR", graph):
                for x in range(self.w):
                    hits = "".join(f" {d}@{c}" for d, _, c, _ in cells[y*self.w+x])
                    lines.append(f"costs {name} {x} {y}{hits}\n")
        return "".join(lines) + self.winners(graph) + self.mutual(graph)

    def query(self, mode, side, x, y):
        edges = self.graph()[side][y*self.w+x]
        if mode == 3:
            n = len(edges)
            reply = "".join(f"{i} {n-i} {n-i}\n" for i in range(n+1))
            return self.request(mode, side, x, y), reply
        if mode == 4 and edges:
            reply = "".join(f"{d} {c} {q} {y} {' '.join(map(str, ends))}\n"
                            for d, q, c, ends in edges)
            return self.request(mode, side, x, y), reply + top(edges) + "\n"
        result = "".join(f"{d} {other} {y}\n" for d, other, *_ in edges)
        return self.request(mode, side, x, y), result or "border\n"


def top(edges):
    options = [f"{d}@{c}" for c, d in sorted((e[2], e[0]) for e in edges)]
    return " ".join((options+["-", "-"])[:2])


def textured(w=7, h=5, d=4, r=1, margin=1):
    a = [(i*71 + i*i*13) % 256 for i in range(w*h)]
    b = [a[min(i+1, i//w*w+w-1)] for i in range(w*h)]
    return Scene(w, h, d, r, margin, a, b)


def points(mode):
    for p in (textured(), textured(5, 5, 4, 2), textured(4, 1, 3, 0), textured(3, 1, 0, 0)):
        for side in range(2):
            for y in range(p.h):
                for x in range(p.w):
                    yield p.query(mode, side, x, y)


def scenes():
    yield textured()
    yield textured(6, 6, 3, 2)
    yield textured(3, 3, 0, 1)
    for margin in (1, 3, 4):
        yield Scene(3, 1, 2, 0, margin, [0, 3, 6], [0, 3, 6])
    yield Scene(4, 1, 3, 0, 1, [9]*4, [9]*4)
    yield Scene(3, 1, 1, 0, 1, [1, 2, 7], [1, 9, 7])
    yield Scene(3, 1, 1, 0, 1, [1, 2, 7], [1, 2, 7])


def tiny():
    from itertools import product
    for row in product(range(3), repeat=6):
        for d in (1, 2):
            yield Scene(3, 1, d, 0, 1, list(row[:3]), list(row[3:]))


def stream(p, sizes, mode=8, config=(), suffix="", cut=0, events=None):
    graph = p.graph()
    answers = p.answers(graph)
    request = p.request(mode, *config, len(sizes), *sizes)
    header = 8 + len(config) + len(sizes)
    fields = request.split()[:header+sum(sizes)*2*p.w-cut]
    request = " ".join(fields) + suffix
    reply = ""
    count = 0
    released = 0
    for batch, n in enumerate(sizes):
        count += n
        if header+count*2*p.w > len(fields):
            return request, reply + f"incomplete {len(fields)+1} missing\n"
        if events:
            reply += events.get(batch, "")
        while released < count:
            if released >= p.r and released+p.r >= count:
                break
            row = answers[released*p.w:(released+1)*p.w]
            reply += f"early {count} {released} " + " ".join(map(str, row)) + "\n"
            released += 1
    if suffix or count != p.h:
        reason = "extra" if suffix else "rows"
        return request, reply + f"incomplete {len(fields)+1} {reason}\n"
    summary = p.mutual(graph).split("counts ")[1]
    return request, reply + "complete\ncounts " + summary + p.report(graph)


def streams():
    for p in [textured(5, 4, 3, 1), textured(6, 6, 4, 2), textured(3, 2, 1, 0)]:
        for i in range(p.h+1):
            yield stream(p, [i, 0, p.h-i])
        yield stream(p, [1]*p.h)
    p = textured(4, 5, 2, 1)
    yield stream(p, [2, 2])
    yield stream(p, [4, 1], cut=1)
    yield stream(p, [0, 4, 1], suffix=" 0")
    yield stream(p, [])
    yield "8 0 2 2 0 0 1 6", "error 8 chunks\n"
    yield "8 0 2 2 0 0 1 1 3", "error 9 chunk\n"
    yield "8 0 2 2 0 0 1 2 1 2", "error 10 rows\n"


def bands():
    # At left x=3 the first two shifts belong to distinct slots (d=0,2)
    # or to the same slot (d=0,1). Losing the second can change confidence.
    yield Scene(4, 1, 3, 0, 1, [5]*4, [8, 5, 9, 5])
    yield Scene(4, 1, 3, 0, 2, [5]*4, [8, 6, 9, 5])
    yield Scene(4, 1, 3, 0, 2, [5]*4, [8, 9, 6, 5])
    yield textured(4, 4, 0, 1)
    yield textured(6, 7, 4, 1)
    yield textured(6, 6, 5, 2)


def split_cases():
    for p in bands():
        for slots in range(1, 5):
            sizes = [1]*p.h if slots == 2 else [p.h//2, 0, p.h-p.h//2]
            yield stream(p, sizes, 9, [slots])
    yield "9 0 2 2 0 0 1 0", "error 8 slots\n"
    yield "9 0 2 2 0 0 1 5", "error 8 slots\n"


def retry_case(p, sizes, slots, kind, batch, mode=10, reverse=0):
    config = [slots, kind, batch]
    if mode == 13:
        config.append(reverse)
    events = {}
    if kind:
        name = ["", "range", "pair", "missing", "crossed", "round", "rows", "left",
                "right", "history", "cost", "slot", "totals"][kind]
        known = sum(sizes[:batch])
        oldest = max(0, known-2*p.r-1)
        answers = p.answers(p.graph())
        released = [v for i, v in enumerate(answers)
                    if i//p.w < known and (i//p.w < p.r or i//p.w+p.r < known)]
        hist = [released.count(d) for d in range(p.d+1)]
        counts = [released.count(c) for c in "BARD"] + [sum(hist)]
        events[batch] = (f"retry {batch+1} {name} {known} {oldest}\ncounts "
                         + " ".join(map(str, counts)) + f"\nhist {hist}\n")
    return stream(p, sizes, mode, config, events=events)


def retries():
    for kind in range(13):
        yield retry_case(textured(5, 6, 3, 1), [4, 2], 2, kind, 1)
    yield retry_case(textured(4, 5, 2, 1), [0, 2, 3], 4, 9, 0)
    yield retry_case(textured(4, 5, 2, 1), [0, 2, 3], 1, 2, 2)
    yield "10 0 3 1 1 0 1 2 13", "error 9 fault\n"
    yield "10 0 3 1 1 0 1 2 1 3", "error 10 batch\n"
    yield "10 0 3 1 1 0 1 1 1 0 1 1", "error 10 scenario\n"
    yield "10 0 3 1 1 0 1 2 4 0 1 1", "error 10 scenario\n"
