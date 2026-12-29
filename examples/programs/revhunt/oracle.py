"""A possible world is the set of tests that failed with one planted change."""


def graphs():
    for mask in range(8):
        yield ("R A:R B:R" + (",A" if mask & 1 else "") + " C:R"
               + (",A" if mask & 2 else "") + (",B" if mask & 4 else "") + " T:C,B,A")


class Search:
    def __init__(self, text):
        self.text = text
        self.names = []
        self.parents = []
        children = []
        for word in text.split():
            name, _, tail = word.partition(":")
            i = len(self.names)
            self.names.append(name)
            children.append([])
            self.parents.append(sorted(self.names.index(p) for p in tail.split(",") if p))
            for p in self.parents[-1]:
                children[p].append(i)
        self.tip = len(children)-1
        self.worlds = {}
        for cause in range(1, self.tip+1):
            failed = {cause}
            for i in range(cause, self.tip):
                if i in failed:
                    failed.update(children[i])
            assert self.tip in failed and 0 not in failed
            self.worlds[cause] = failed
        self.reset(1)

    def reset(self, run):
        self.live = list(self.worlds)
        self.run = run
        self.log = []
        self.closed = {0, self.tip}

    def report(self, value, name):
        if name not in self.names:
            return "reject unknown"
        t = self.names.index(name)
        if t in self.closed:
            return "reject closed"
        lost = [c for c in self.live if value != "skip"
                and (t in self.worlds[c]) != (value == "fail")]
        if len(lost) == len(self.live):
            return "reject conflict"
        self.live = [c for c in self.live if c not in lost]
        self.closed.add(t)
        self.log.append(f"{value}-{name}[" + ",".join(self.names[i] for i in lost) + "]")
        return f"ok {len(self.log)}"

    def state(self):
        return " ".join([f"run {self.run} v{len(self.log)} live",
                         *(self.names[i] for i in self.live), "log", *self.log])

    def causes(self):
        paths = []
        for cause in self.live:
            path = [self.tip]
            while path[-1] != cause:
                path.append(next(p for p in self.parents[path[-1]] if p in self.worlds[cause]))
            paths.append(">".join(self.names[i] for i in reversed(path)))
        return "causes " + " ".join(paths)

    def execute(self, cmd):
        if cmd == "causes":
            return self.causes()
        if cmd == "rank":
            return " ".join(["rank", *map(self.detail, sorted(self.scores(2)))])
        if cmd == "singles":
            return " ".join(["tests", *map(self.detail, self.scores(1))])
        if cmd in ("plan 1", "plan 2"):
            return self.plan(int(cmd[-1]))
        if cmd == "state":
            return self.state()
        fields = cmd.split()
        if len(fields) == 2 and fields[0] in ("pass", "fail", "skip"):
            return self.report(*fields)
        raise ValueError(cmd)

    def case(self, script):
        return self.text + "|" + script, " / ".join(self.execute(c) for c in script.split(";"))

    def groups(self, tests):
        from itertools import product
        return [[i for i in self.live if tuple(t in self.worlds[i] for t in tests) == pattern]
                for pattern in product((False, True), repeat=len(tests))]

    def score(self, tests):
        sizes = list(map(len, self.groups(tests)))
        return max(sizes), sum(x*x for x in sizes), len(tests), tests

    def scores(self, budget):
        useful = [i for i in range(1, self.tip) if i not in self.closed
                  and all(self.groups((i,)))]
        from itertools import combinations
        return [self.score(ids) for n in range(1, budget+1) for ids in combinations(useful, n)]

    def label(self, ids):
        return "+".join(self.names[i] for i in ids)

    def detail(self, score):
        worst, squares, _, ids = score
        text = "|".join(",".join(self.names[i] for i in group) for group in self.groups(ids))
        return f"{self.label(ids)}={worst},{squares}[{text}]"

    def plan(self, budget):
        scores = self.scores(budget)
        if len(self.live) == 1:
            return "cause " + self.names[self.live[0]]
        if not scores:
            reasons = []
            for i in range(1, self.tip):
                if i in self.closed:
                    why = "closed"
                else:
                    passed, failed = self.groups((i,))
                    assert not passed or not failed
                    why = "all-pass" if passed else "all-fail"
                reasons.append(self.names[i] + "=" + why)
            return " ".join(["ambiguous", *(self.names[c] for c in self.live), "tests", *reasons])
        records = [self.label(s[-1]) for i, s in enumerate(scores) if s == min(scores[:i+1])]
        return ("choose " + " next ".join(map(self.detail, sorted(scores)[:2]))
                + " winners " + " ".join(records))
