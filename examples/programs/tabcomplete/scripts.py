"""Flat catalog oracle. Recompute from all accepted rows after every action."""


class Trace:
    def __init__(self, api, sources, line, pos):
        self.api = api
        self.initial = api.frame("S", line.raw, pos, sources)
        self.sources = list(sources)
        self.versions = [1] * len(sources)
        self.saved = []
        self.number = 0
        self.history = []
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
        self.active = True
        self.round = 0
        self.pending = False
        self.published = False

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
            if not self.active:
                self.text += f"reject inactive {number} {key}\n"
                continue
            if number != self.number:
                self.text += f"reject request {number} {key}\n"
                continue
            i = [s[0] for s in self.sources].index(key)
            if turn != self.passes[i] + 1 or self.retired[i]:
                self.text += f"reject pass {number} {key}\n"
                continue
            self.pending = False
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

        if self.active and all(self.retired) and not self.published:
            self.history.insert(0, (self.number, list(self.versions), self.line.raw, self.pos, hits))
            del self.history[2:]
            self.published = True
            self.text += f"final {self.number} {len(hits)}\n"
            for name, _ in hits:
                self.text += self.api.splice(self.line, self.pos, name)

    def step(self, op, arg):
        if op == "z":
            self.text += f"closed {self.number}\n"
            return op
        if op == "c":
            self.text += f"cancelled {self.number}\n" if self.active else "reject inactive\n"
            self.active = False
            return op
        if op == "a":
            age, rank, raw, pos = arg
            error = ""
            if not self.active:
                error = "inactive"
            elif age >= len(self.history):
                error = "unpublished"
            else:
                number, versions, original, cursor, hits = self.history[age]
                if self.versions != versions:
                    error = "versions"
                elif number != self.number:
                    error = "request"
                elif raw != original:
                    error = "line"
                elif pos != cursor:
                    error = "cursor"
                elif rank >= len(hits):
                    error = "rank"
                else:
                    edit = self.api.splice(self.line, pos, hits[rank][0])
                    self.text += edit.replace("edit", f"applied {number}", 1)
                    self.active = False
            if error:
                self.text += f"reject {error}\n"
            return op + self.api.n(age) + self.api.n(rank) + self.api.n(pos) + self.api.field(raw)
        if op == "x":
            i = [s[0] for s in self.sources].index(arg[0])
            self.sources[i] = arg
            self.versions[i] += 1
            self.text += f"catalog {arg[0]} {self.versions[i]}\n"
            self.start(self.line, self.pos)
            return op + self.api.provider(arg)
        if op == "!":
            number, key = self.saved[0][:2]
            reason = dict(i="provider", v="version", p="pass", s="range",
                          e="range", d="done", r="request", h="source")[arg]
            self.text += f"reject {reason} {number + (arg == 'r')} {1000001 if arg == 'i' else key}\n"
            return op + arg
        if op == "n":
            line, pos = arg
            self.start(line, pos)
            return op + self.api.n(pos) + self.api.field(line.raw)
        if op == "d":
            self.receive(self.saved)
            return op
        assert op in "ph"
        if not self.active:
            self.text += "reject inactive\n"
            return op + self.api.n(arg)
        if self.pending:
            self.text += "reject pending\n"
            return op + self.api.n(arg)
        pages = self.dispatch(arg)
        if op == "h":
            self.saved = pages
            self.pending = bool(pages)
            self.text += f"held {len(pages)}\n"
        else:
            self.receive(pages)
        return op + self.api.n(arg)


def serial(api, sources, line, pos, steps):
    trace = Trace(api, sources, line, pos)
    data = trace.initial + api.n(len(steps))
    for op, arg in steps:
        data += trace.step(op, arg)
        if op != "z":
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


def applications(api):
    src = [(1, "one", api.commands("ab", "aba")), (3, "two", [])]
    pick = ("a", (0, 0, "ab", 1))
    run = ("p", 4)
    end = ("z", None)
    for steps in [
        [pick, run, ("a", (0, 0, "ac", 1)), ("a", (0, 0, "ab", 2)),
         ("a", (0, 8, "ab", 1)), pick, pick, end],
        [run, ("n", (api.plain("ab"), 2)), pick, run, ("a", (1, 0, "ab", 1)), end],
        [run, ("c", None), pick, run, end],
        [run, ("x", src[0]), run, ("a", (1, 0, "ab", 1)), pick, end],
        [("h", 1), ("c", None), ("d", None), end],
        [("d", None), pick, end],
    ]:
        yield serial(api, src, api.plain("ab"), 1, steps)


def revisions(api):
    src = [(9, "early", api.commands("ab", "ax")), (1, "late", api.commands("xx", "ab", "ab"))]
    yield serial(api, src, api.plain("a"), 1, [("p", 1), ("p", 1), ("p", 1)])
    yield serial(api, src, api.plain("a"), 1, [
        ("h", 1), ("p", 1), *[("!", tag) for tag in "rivpsedh"],
        ("d", None), ("d", None), ("p", 2), ("d", None)])
    yield serial(api, src, api.plain("a"), 1, [
        ("p", 1), ("h", 1), ("x", (1, "new", api.commands("ab", "aa"))),
        ("p", 1), ("d", None), ("p", 1)])
    yield serial(api, [], api.plain(""), 0, [("p", 0)])


def typing(api):
    sources = [(8, "a", api.commands("ab", "ac", "abx", "ax")), (4, "b", api.commands("ab", "b"))]
    for other in [(api.plain("b"), 1), (api.plain("ab"), 2)]:
        yield serial(api, sources, api.plain("ab"), 1, [
            ("p", 1), ("h", 2), ("n", other), ("p", 1), ("d", None),
            ("n", (api.plain("ab"), 1)), ("p", 1), ("d", None), ("p", 3)])
    yield serial(api, sources, api.plain("a"), 1, [
        ("h", 1), ("n", (api.plain("a"), 1)), ("d", None), ("p", 8)])
