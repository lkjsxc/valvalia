"""Flat catalog oracle. Recompute from all accepted rows after every action."""


class Trace:
    def __init__(self, api, sources, line, pos):
        self.api = api
        self.initial = api.frame("S", line.raw, pos, sources)
        self.sources = list(sources)
        self.versions = [1] * len(sources)
        self.saved = []
        self.reverse = False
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
        self.pending = set()
        self.discarded = 0
        self.applied = None
        self.published = False

    def dispatch(self, budget):
        self.round += 1
        pages = []
        for i, (key, tag, rows) in enumerate(self.sources):
            if self.sent[i] == len(rows) and self.round > 1:
                continue
            lo = self.sent[i]
            hi = min(len(rows), lo + (budget[i] if isinstance(budget, tuple) else budget))
            self.sent[i] = hi
            count = sum(bool(self.api.winners(self.line, self.pos, [(key, tag, [row])]))
                        for row in rows[lo:hi])
            pages.append((self.number, key, self.versions[i], self.round, lo, hi, hi == len(rows), count))
        return pages

    def receive(self, pages):
        for number, key, version, turn, lo, hi, done, count in (pages[::-1] if self.reverse else pages):
            if not self.active:
                self.discarded += count
                self.text += f"reject inactive {number} {key}\n"
                continue
            if number != self.number:
                self.discarded += count
                self.text += f"reject request {number} {key}\n"
                continue
            i = [s[0] for s in self.sources].index(key)
            if turn != self.passes[i] + 1 or self.retired[i]:
                self.discarded += count
                self.text += f"reject pass {number} {key}\n"
                continue
            self.pending.discard(key)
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

    def inspect(self):
        state = "published" if self.published else "searching"
        if not self.active:
            state = "applied" if self.applied else "cancelled"
        out = f"status {self.number} {state} {self.pos} {self.api.field(self.line.raw)}\n"
        for i, (key, _, rows) in enumerate(self.sources):
            status = "done" if self.retired[i] else ("waiting" if key in self.pending else "ready")
            out += (f"provider {key} {self.versions[i]} {self.passes[i]} {self.seen[i]} "
                    f"{self.sent[i]} {len(rows)} {status}\n")
        out += f"discarded {self.discarded}\n"
        for number, key, version, turn, lo, hi, _, count in self.saved:
            out += f"saved {number} {key} {version} {turn} {lo} {hi} {count}\n"
        for number, versions, _, _, hits in reversed(self.history):
            if not self.active:
                verdict = "inactive"
            elif versions != self.versions:
                verdict = "versions"
            elif number != self.number:
                verdict = "request"
            else:
                verdict = "applicable"
            out += f"choices {number} {len(hits)} {verdict}\n"
        if self.applied:
            line, pos = self.applied
            out += f"edit {pos} {self.api.field(line.raw)}\n"
        return out

    def step(self, op, arg):
        if op == "u":
            if self.applied is None:
                self.text += "reject unapplied\n"
            else:
                self.start(*self.applied)
            return op
        if op == "o":
            pages = [page for page in self.saved if page[1] == arg]
            if pages:
                self.receive(pages)
            else:
                self.text += "reject missing\n"
            return op + self.api.n(arg)
        if op in ("w", "r"):
            if op == "r":
                self.reverse = not self.reverse
            return op
        if op == "z":
            self.text += f"closed {self.number}\n"
            return op
        if op == "c":
            self.text += f"cancelled {self.number}\n" if self.active else "reject inactive\n"
            self.active = False
            return op
        if op == "a":
            selected, rank, raw, pos = arg
            choices = [item for item in self.history if item[0] == selected]
            error = ""
            if not self.active:
                error = "inactive"
            elif not choices:
                error = "unpublished"
            else:
                number, versions, original, cursor, hits = choices[0]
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
                    # The resume traces select a whole command, with no neighbors.
                    changed = self.api.Line().word(("q", hits[rank][0]))
                    self.applied = changed, len(changed.raw)
                    self.active = False
            if error:
                self.text += f"reject {error}\n"
            return op + self.api.n(selected) + self.api.n(rank) + self.api.n(pos) + self.api.field(raw)
        if op == "x":
            i = [s[0] for s in self.sources].index(arg[0])
            self.sources[i] = arg
            self.versions[i] += 1
            self.text += f"catalog {arg[0]} {self.versions[i]}\n"
            self.start(self.line, self.pos)
            return op + self.api.provider(arg)
        if op == "!":
            number, key = self.saved[0][:2]
            self.discarded += self.saved[0][-1]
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
        assert op in "phfg"
        param = (self.api.n(len(arg)) + "".join(map(self.api.n, arg)) if isinstance(arg, tuple)
                 else self.api.n(arg))
        if not self.active:
            self.text += "reject inactive\n"
            return op + param
        if self.pending:
            self.text += "reject pending\n"
            return op + param
        pages = self.dispatch(arg)
        if op in "hg":
            self.saved = pages
            self.pending = {p[1] for p in pages}
            self.text += f"held {len(pages)}\n"
        else:
            self.receive(pages)
        return op + param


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
    pick = ("a", (1, 0, "ab", 1))
    run = ("p", 4)
    end = ("z", None)
    for steps in [
        [pick, run, ("a", (1, 0, "ac", 1)), ("a", (1, 0, "ab", 2)),
         ("a", (1, 8, "ab", 1)), pick, pick, end],
        [run, ("n", (api.plain("ab"), 2)), pick, run, ("a", (1, 0, "ab", 1)), end],
        [run, ("c", None), pick, run, end],
        [run, ("x", src[0]), run, pick, ("a", (2, 0, "ab", 1)), end],
        [run, ("n", (api.plain("ab"), 1)), run, pick, ("a", (2, 0, "ab", 1)), end],
        [run, ("n", (api.plain("ab"), 1)), run,
         ("n", (api.plain("ab"), 1)), run, pick, ("a", (3, 0, "ab", 1)), end],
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


def live(api):
    # Actual newline boundaries. Interleave commands, late deliveries and
    # inspection on the very same owner, then reopen the connection.
    jobs = [(8, "first", api.commands("ab", "a b")),
            (2, "second", api.commands("a b", "a\\b"))]
    line = api.Line().word(("q", "ab"))
    trace = Trace(api, jobs, line, 2)
    opening = api.frame("L", line.raw, 2, jobs)
    yield opening, trace.text
    yield opening, "error open 0\n"
    yield "+n1:1:\"", "error quote 0\n"
    yield "+f1:3:", "error budgets 2\n"
    yield "+q", "error op 1\n"
    for op, arg in [
        ("?", None), ("h", 2), ("o", 8), ("?", None), ("p", 1),
        ("o", 2), ("?", None), ("n", (api.plain("a"), 1)), ("d", None),
        ("?", None), ("p", 2), ("a", (1, 0, line.raw, 2)), ("?", None),
        ("x", jobs[0]), ("p", 2), ("?", None), ("a", (2, 0, "a", 1)),
        ("a", (3, 0, "a", 1)), ("?", None), ("u", None), ("p", 2),
        ("?", None), ("c", None), ("?", None), ("z", None),
    ]:
        if op == "?":
            yield "+?", trace.inspect()
            continue
        trace.text = ""
        command = trace.step(op, arg)
        if op != "z":
            trace.report()
        yield "+" + command, trace.text
    yield "+?", "error closed 0\n"
    yield "+d", "error closed 0\n"
    yield opening, "request 5\n"
    yield "+?", ('status 5 searching 2 4:"ab"\nprovider 8 1 0 0 0 2 ready\n'
                 'provider 2 1 0 0 0 2 ready\ndiscarded 0\n')
    yield "+z", "closed 5\n"
