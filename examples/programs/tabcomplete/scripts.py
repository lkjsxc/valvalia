"""Flat catalog oracle. Recompute from all accepted rows after every action."""


class Trace:
    def __init__(self, api, sources, line, pos):
        self.api = api
        self.initial = api.frame("S", line.raw, pos, sources)
        self.sources = list(sources)
        self.versions = [1] * len(sources)
        self.saved = []
        self.number = 0
        self.text = ""
        self.start(line, pos)

    def start(self, line, pos):
        self.number += 1
        self.line, self.pos = line, pos
        self.text += f"request {self.number}\n"
        self.sent = [0] * len(self.sources)
        self.seen = [0] * len(self.sources)
        self.passes = [0] * len(self.sources)
        self.retired = [False] * len(self.sources)
        self.round = 0

    def dispatch(self, budget):
        self.round += 1
        pages = []
        for i, (key, tag, rows) in enumerate(self.sources):
            if self.sent[i] == len(rows) and self.round > 1:
                continue
            lo = self.sent[i]
            hi = min(len(rows), lo + budget)
            self.sent[i] = hi
            count = sum(bool(self.api.winners(self.line, self.pos, [(key, tag, [row])]))
                        for row in rows[lo:hi])
            pages.append((self.number, key, self.versions[i], self.round, lo, hi, hi == len(rows), count))
        return pages

    def receive(self, pages):
        for number, key, version, turn, lo, hi, done, count in pages:
            if number != self.number:
                self.text += f"reject request {number} {key}\n"
                continue
            i = [s[0] for s in self.sources].index(key)
            self.seen[i] = hi
            self.passes[i] = turn
            self.retired[i] = done
            self.text += f"page {number} {key} {version} {turn} {lo} {hi} {int(done)} {count}\n"

    def report(self):
        visible = []
        for i, (key, tag, rows) in enumerate(self.sources):
            self.text += (f"slot {key} {self.sent[i]} {self.seen[i]} {self.passes[i]} "
                          f"{int(self.retired[i])}\n")
            visible.append((key, tag, rows[:self.seen[i]]))
        hits = self.api.winners(self.line, self.pos, visible)
        self.text += self.api.report(self.line, self.pos, hits).replace("matches", "partial", 1)

    def step(self, op, arg):
        if op == "n":
            line, pos = arg
            self.start(line, pos)
            return op + self.api.n(pos) + self.api.field(line.raw)
        if op == "d":
            self.receive(self.saved)
            return op
        assert op in "ph"
        pages = self.dispatch(arg)
        if op == "h":
            self.saved = pages
            self.text += f"held {len(pages)}\n"
        else:
            self.receive(pages)
        return op + self.api.n(arg)


def serial(api, sources, line, pos, steps):
    trace = Trace(api, sources, line, pos)
    data = trace.initial + api.n(len(steps))
    for op, arg in steps:
        data += trace.step(op, arg)
        trace.report()
    return data, trace.text


def rounds(api):
    names = ["ab", "a", "b", "ab"]
    for cut in range(len(names) + 1):
        sources = [(7, "first", api.commands(*names[:cut])),
                   (3, "second", api.commands(*names[cut:]))]
        yield serial(api, sources, api.plain("a"), 1, [("p", n) for n in (0, 1, 2, 1, 1)])
    line = api.Line().word(("q", "go")).spaces(1).word(("p", "a"), ("q", "b"))
    yield serial(api, api.SOURCES, line, 6, [("p", n) for n in (2, 2, 3, 1)])


def typing(api):
    sources = [(8, "a", api.commands("ab", "ac", "abx", "ax")), (4, "b", api.commands("ab", "b"))]
    for other in [(api.plain("b"), 1), (api.plain("ab"), 2)]:
        yield serial(api, sources, api.plain("ab"), 1, [
            ("p", 1), ("h", 2), ("n", other), ("p", 1), ("d", None),
            ("n", (api.plain("ab"), 1)), ("p", 1), ("d", None), ("p", 3)])
    yield serial(api, sources, api.plain("a"), 1, [
        ("h", 1), ("n", (api.plain("a"), 1)), ("d", None), ("p", 8)])
