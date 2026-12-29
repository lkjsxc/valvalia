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
        self.held = None
        self.slots = 0
        self.reset(1)

    def reset(self, run):
        self.live = list(self.worlds)
        self.run = run
        self.log = []
        self.answers = []
        self.open = {}
        self.saved = "saved 0.0"
        self.previous = None
        self.stats = "visits 0 scores 0 groups 0 reply 0"
        self.serial = 0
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
        self.answers.append((t, value))
        self.log.append(f"{value}-{name}[" + ",".join(self.names[i] for i in lost) + "]")
        return f"ok {len(self.log)}"

    def state(self):
        return " ".join([f"run {self.run} v{len(self.log)} live",
                         *(self.names[i] for i in self.live), "log", *self.log])

    def path(self, cause, node):
        path = [node]
        while path[-1] != cause:
            path.append(next(p for p in self.parents[path[-1]] if p in self.worlds[cause]))
        return ">".join(self.names[i] for i in reversed(path))

    def causes(self):
        return "causes " + " ".join(self.path(c, self.tip) for c in self.live)

    def why(self, name):
        if name not in self.names:
            return "reject unknown"
        c = self.names.index(name)
        if c == 0:
            return f"excluded {name} root pass"
        witness = []
        for step, (t, value) in enumerate(self.answers, 1):
            expected = "fail" if t in self.worlds[c] else "pass"
            if value not in ("skip", expected):
                assert c not in self.live
                prefix = f"excluded {name} v{step} {self.names[t]} actual {value} predicted {expected}"
                if expected == "fail":
                    return prefix + " path " + self.path(c, t)
                parents = [self.names[i] for i, world in self.worlds.items() if t in world]
                return prefix + " ancestors " + " ".join([self.names[0], *parents])
            witness.append(f"{self.names[t]}={expected}" + ("(skipped)" if value == "skip" else ""))
        assert c in self.live
        return " ".join(["possible", self.path(c, self.tip), "evidence", *witness])

    def compare(self, x, y):
        if x not in self.names or y not in self.names:
            return "reject unknown"
        a, b = ids = tuple(sorted([self.names.index(x), self.names.index(y)]))
        if a == b:
            return "reject same"
        if self.closed.intersection(ids):
            return "reject closed"
        pair = self.score(ids)
        scores = self.scores(2)
        if pair not in scores:
            return "reject constant"
        best = min(scores)
        labels = ["worst", "squares", "width", "ids"]
        by = next((labels[i] for i in range(4) if best[i] != pair[i]), "optimal")
        text = self.pending() + " provisional " if self.open else ""
        text += f"pair {self.detail(pair)} best {self.detail(best)} by {by}"
        for tests in (ids, (b, a)):
            pp, pf, fp, ff = map(len, self.groups(tests))
            branches = [("pass", pp, pf), ("fail", fp, ff), ("skip", pp+fp, pf+ff)]
            split = [f"{v}={p},{f}" + ("*" if p and f else "") for v, p, f in branches]
            text += " then " + ">".join(self.names[t] for t in tests) + "[" + " ".join(split) + "]"
        return text

    def execute(self, cmd):
        if cmd.startswith("outlook "):
            from itertools import product
            if not self.open:
                return "reject empty"
            text = "outlook " + self.pending()
            for branch in product(("pass", "fail", "skip"), repeat=len(self.open)):
                trial = Search(self.text)
                trial.closed = self.closed.union(self.open.values())
                trial.live = [c for c in self.live if all(
                    v == "skip" or (t in self.worlds[c]) == (v == "fail")
                    for t, v in zip(self.open.values(), branch))]
                text += " [" + "+".join(branch)
                if trial.live:
                    live = " ".join(self.names[c] for c in trial.live)
                    text += f" live {live} -> {trial.plan(int(cmd[-1]))}]"
                else:
                    text += " conflict]"
            return text
        if cmd.startswith("why "):
            return self.why(cmd.split()[1])
        if cmd.startswith("compare "):
            return self.compare(*cmd.split()[1:])
        if cmd.startswith("mode "):
            _, width, order = cmd.split()
            if width not in ("1", "2", "3", "4"):
                return "reject layout"
            if order not in ("serial", "first", "last"):
                return "reject order"
            self.slots = int(width)
            return "ready"
        if self.slots and (cmd.startswith("plan ") or cmd.startswith("issue ") and not self.open):
            _, self.saved = self.summary(self.slots, int(cmd[-1]))
        if cmd.startswith("hold "):
            _, width, budget = cmd.split()
            if width not in ("1", "2", "3", "4") or budget not in ("1", "2"):
                return "reject layout"
            if self.held:
                return "reject occupied"
            self.held = (self.run, len(self.log), int(width), int(budget), self.previous)
            return f"held {self.run}.{len(self.log)}"
        if cmd.startswith("deliver "):
            fault = cmd.split()[1]
            if fault not in ("ok", "slot", "version", "missing", "duplicate", "count", "visits", "group", "size"):
                return "reject fault"
            if self.held is None:
                return "reject empty"
            run, v, width, budget, base = self.held
            self.held = None
            if run != self.run or v != len(self.log):
                return "reject stale"
            if fault in ("slot", "version", "missing", "duplicate"):
                return "reject identity"
            if fault != "ok":
                return "reject contents"
            self.previous = base
            result, self.saved = self.summary(width, budget)
            return result
        if cmd == "cost":
            return self.stats
        if cmd == "audit":
            return self.saved
        if cmd.startswith("round "):
            _, width, budget = cmd.split()
            if width not in ("1", "2", "3", "4") or budget not in ("1", "2"):
                return "reject layout"
            result, self.saved = self.summary(int(width), int(budget))
            return result
        if cmd == "causes":
            return self.causes()
        if cmd == "rank":
            return " ".join(["rank", *map(self.detail, sorted(self.scores(2)))])
        if cmd == "singles":
            return " ".join(["tests", *map(self.detail, self.scores(1))])
        if cmd in ("plan 1", "plan 2"):
            prefix = self.pending() + " provisional " if self.open else ""
            return prefix + self.plan(int(cmd[-1]))
        if cmd == "restart":
            self.reset(self.run+1)
            fresh = Search(self.text)
            assert self.causes() == fresh.causes() and self.scores(2) == fresh.scores(2)
            return f"restart {self.run}"
        if cmd == "pending":
            return self.pending()
        if cmd in ("issue 1", "issue 2"):
            if self.open:
                return "reject busy"
            scores = self.scores(int(cmd[-1]))
            if not scores:
                return "reject finished"
            for test in min(scores)[-1]:
                self.serial += 1
                self.open[self.serial] = test
            return self.pending()
        if cmd.startswith("reply "):
            _, run, ticket, name, value = cmd.split()
            if not all(s.isdigit() and len(s) <= 9 for s in (run, ticket)):
                return "reject number"
            if int(run) != self.run:
                return "reject run"
            if int(ticket) not in self.open:
                return "reject ticket"
            if self.names[self.open[int(ticket)]] != name:
                return "reject revision"
            if value not in ("pass", "fail", "skip"):
                return "reject answer"
            status = self.report(value, name)
            if status.startswith("ok "):
                del self.open[int(ticket)]
            return status
        if cmd == "state":
            return self.state()
        fields = cmd.split()
        if len(fields) == 2 and fields[0] in ("pass", "fail", "skip"):
            return "reject busy" if self.open else self.report(*fields)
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

    def pending(self):
        return " ".join(["pending", *(f"{self.run}.{k}={self.names[t]}"
                                      for k, t in self.open.items())])

    def summary(self, width, budget):
        from itertools import combinations
        full = [ids for k in range(1, budget+1)
                for ids in combinations(range(1, self.tip), k)]
        tag = f"{self.run}.{len(self.log)}"
        result, audit = "round " + tag, "saved " + tag
        scores = self.scores(budget)
        leaders = 0
        for slot in range(width):
            owned = [s for s in scores if s[-1] in full[slot::width]]
            leaders += min(len(owned), 2)
            result += f" [{slot} {len(owned)}"
            audit += f" [{slot} "
            for *_, ids in owned:
                masks = [sum(1 << i for i in group) for group in self.groups(ids)]
                audit += self.label(ids) + "=" + ",".join(map(str, masks)) + " "
            for *_, ids in sorted(owned)[:2]:
                result += " " + self.label(ids) + "=" + ",".join(
                    str(len(g)) for g in self.groups(ids))
            audit += "]"
            result += "]"
        n = len(scores)
        visits = 0 if self.previous == (width, budget) else n*len(self.live)
        self.previous = (width, budget)
        self.stats = (f"visits {visits} scores {n} groups {32*n} reply "
                      f"{64*width + 48*n + 72*leaders}")
        if self.open:
            result += " " + self.pending() + " provisional"
        return result + " " + self.plan(budget), audit

    def hunt(self, cause, skips, budget, reverse):
        direction = "last" if reverse else "first"
        tape = "".join("s" if skips & (1 << (t-1)) else "f" if t in self.worlds[cause] else "p"
                       for t in range(1, self.tip))
        request = f"{self.text}|play {budget} {direction} {tape}"
        trace = ""
        used_pair = False
        while True:
            trace += "[" + ",".join(self.names[i] for i in self.live) + "]"
            scores = self.scores(budget)
            if self.open:
                trace += "?"
            elif not scores:
                trace += "unique" if len(self.live) == 1 else "ambiguous"
                return used_pair, (request, trace)
            else:
                self.execute(f"issue {budget}")
                used_pair |= len(self.open) == 2
            if scores:
                trace += self.label(min(scores)[-1])
            serial = (max if reverse else min)(self.open)
            t = self.open[serial]
            value = {"s": "skip", "p": "pass", "f": "fail"}[tape[t-1]]
            trace += f" {self.names[t]}={value} "
            status = self.execute(f"reply 1 {serial} {self.names[t]} {value}")
            assert status.startswith("ok ") and cause in self.live


def exhaustive():
    total = reverse = 0
    for graph in graphs():
        commands, answers = [], []
        for cause in range(1, 5):
            for skips in range(8):
                for budget in (1, 2):
                    pair, case = Search(graph).hunt(cause, skips, budget, False)
                    commands.append(case[0].split("|")[1])
                    answers.append(case[1])
                    total += 1
                    if pair:
                        _, (line, answer) = Search(graph).hunt(cause, skips, budget, True)
                        commands.append(line.split("|")[1])
                        answers.append(answer)
                        reverse += 1
        assert len(commands) == len(answers) == 96
        yield graph + "|" + ";".join(commands), " / ".join(answers)
    assert total == 512 and reverse > 0
    print(f"oracle searches {total} plus {reverse} reversed")
