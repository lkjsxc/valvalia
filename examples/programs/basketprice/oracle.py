"""Expected checkout transcript, computed before executing either program."""
from collections import Counter
from itertools import combinations
import re


class Fault(Exception):
    pass


def require(ok, field, reason):
    if not ok:
        raise Fault(field, reason)


class Row:
    def __init__(self, line):
        require(len(line.encode()) <= 128, 0, "length")
        self.parts = re.findall(r"[^ \t\r\n\f]+", line)

    def count(self, n):
        require(len(self.parts) == n, min(len(self.parts), n) + 1, "arity")

    def word(self, pos):
        text = self.parts[pos - 1]
        require(re.fullmatch("[a-zA-Z0-9]{1,16}", text), pos, "name")
        return text

    def number(self, pos, low, high):
        text = self.parts[pos - 1]
        require(re.fullmatch("[0-9]+", text), pos, "number")
        require(low <= int(text) <= high, pos, "range")
        return int(text)


class Basket:
    def __init__(self):
        self.scans = {}
        self.next = 1
        self.rev = 0
        self.memo = set()
        self.searches = self.states = self.hits = self.retries = self.peak = 0


class Model:
    def __init__(self, emit):
        self.emit = emit
        self.prices = {}
        self.rules = {}
        self.initial = {}
        self.serials = {}
        self.release_order = {}
        self.holds = {}
        self.sales = {}
        self.archived = {}
        self.next_hold = 1
        self.fresh = False
        self.batch_no = 0
        self.queue = []
        self.ready = set()
        self.attempt = {}
        self.proposed = {}
        self.started = False
        self.baskets = {i: Basket() for i in range(1, 5)}

    def lookup(self, row, pos):
        code = row.word(pos)
        require(code in self.prices, pos, "unknown")
        return code

    def matches(self, b, name):
        codes, off = self.rules[name]
        for picks in combinations(b.scans, len(codes)):
            if sorted(b.scans[i] for i in picks) == codes:
                yield picks

    def by_scan(self, b, available):
        """Assign the oldest undecided scan, or pay full price for it."""
        eligible = [(name, picks) for name in available for picks in self.matches(b, name)]
        best = (0, ())

        def visit(unassigned, chosen, names, saving):
            nonlocal best
            if not unassigned:
                best = min(best, (-saving, tuple(sorted(chosen))))
                return
            first = min(unassigned)
            visit(unassigned - {first}, chosen, names, saving)
            for name, picks in eligible:
                if name in names or first not in picks or not unassigned.issuperset(picks):
                    continue
                visit(unassigned.difference(picks), chosen + [(name, picks)],
                      names | {name}, saving + self.rules[name][1])

        visit(set(b.scans), [], set(), 0)
        return best[1]

    def optimum(self, b, available):
        if len(b.scans) >= 6:
            return self.by_scan(b, available)
        plans = [(0, (), set())]
        for name in sorted(available):
            off = self.rules[name][1]
            matches = list(self.matches(b, name))
            plans += [(cost - off, plan + ((name, picks),), used.union(picks))
                      for cost, plan, used in plans for picks in matches
                      if used.isdisjoint(picks)]
        plans.sort(key=lambda p: p[:2])
        return plans[0][1]

    def searches(self, b, retry=False):
        # Count reachable vertices and repeated incoming edges separately
        # from enumerating complete assignments for the expected answer.
        b.searches += 1
        b.retries += int(retry)
        if self.fresh:
            b.memo.clear()
        current = self.audit()
        todo = [(tuple(sorted(current)), frozenset(b.scans))]
        while todo:
            names, left = todo.pop()
            if not names or not left:
                continue
            if (names, left) in b.memo:
                b.hits += 1
                continue
            b.memo.add((names, left))
            b.states += 1
            todo.append((names[1:], left))
            for picks in self.matches(b, names[0]):
                if left.issuperset(picks):
                    todo.append((names[1:], left.difference(picks)))
        b.peak = max(b.peak, len(b.memo))
        return self.optimum(b, current)

    def show(self, b, plan):
        saved = 0
        for name, picks in plan:
            off = self.rules[name][1]
            saved += off
            self.emit("use", name, *picks, off)
        gross = sum(self.prices[x] for x in b.scans.values())
        self.emit("price", gross, saved, gross - saved)

        self.receipt(b, plan)

    def receipt(self, b, plan):
        lines = {}
        for name, picks in plan:
            left = self.rules[name][1]
            for serial in sorted(picks):
                assert serial not in lines
                share = min(left, self.prices[b.scans[serial]])
                lines[serial] = (name, share)
                left -= share
            assert left == 0
        net = 0
        for serial, code in b.scans.items():
            name, share = lines.get(serial, ("-", 0))
            price = self.prices[code]
            self.emit("line", serial, code, price, name, share, price - share)
            net += price - share
        assert net == sum(self.prices[x] for x in b.scans.values()) - sum(
            self.rules[n][1] for n, _ in plan)
        self.emit("total", net)

    def audit(self, report=False):
        held = Counter(name for _, plan in self.holds.values() for name, _ in plan)
        sold = Counter(name for _, plan in self.sales.values() for name, _ in plan)
        free = {}
        for name, initial in self.initial.items():
            free[name] = initial - held[name] - sold[name]
            assert free[name] >= 0
            if report:
                self.emit("stock", name, initial, free[name], held[name], sold[name])
        return {n for n, count in free.items() if count}

    def unlocked(self, lane):
        require(all(other != lane for other, _ in self.holds.values()), 2, "locked")

    def coupons(self):
        for name, count in self.initial.items():
            table = self.serials[name]
            for index, number in enumerate(table, 1):
                if number is None:
                    self.emit("coupon", name, index, "free")
                else:
                    assert number in self.sales or number in self.holds
                    status = "sold" if number in self.sales else "held"
                    self.emit("coupon", name, index, status, number)
            if count > len(table):
                self.emit("unused", name, len(table) + 1, count)

    def reserve(self, lane, plan):
        for name, _ in plan:
            table = self.serials[name]
            free = [i for i, value in enumerate(table) if value is None]
            if free:
                i = max(free, key=lambda j: self.release_order[name, j])
                table[i] = self.next_hold
            else:
                assert len(table) < self.initial[name]
                table.append(self.next_hold)
        self.holds[self.next_hold] = lane, plan
        self.emit("hold", self.next_hold, "lane", lane)
        self.next_hold += 1

    def settle(self, number, sale):
        require(number in self.holds, 2, "ticket")
        lane, plan = self.holds.pop(number)
        self.emit("sale" if sale else "cancel", number, "lane", lane)
        if not sale:
            for name, _ in plan:
                index = self.serials[name].index(number)
                self.serials[name][index] = None
                self.release_order[name, index] = max(self.release_order.values(), default=0) + 1
        if sale:
            self.sales[number] = lane, plan
            b = self.baskets[lane]
            saved = Basket()
            saved.scans = b.scans.copy()
            self.archived[number] = saved
            self.show(b, plan)
            b.scans.clear()
            b.rev += 1
            b.memo.clear()

    def close(self):
        if self.queue:
            self.emit("abort", self.batch_no)
            self.queue.clear()
        for number in list(self.holds):
            self.settle(number, False)
            self.audit(True)
        codes = [code for b in self.archived.values() for code in b.scans.values()]
        gross = sum(self.prices[c] for c in codes)
        savings = sum(self.saving(plan) for _, plan in self.sales.values())
        for lane, b in self.baskets.items():
            self.emit("cache", lane, len(b.memo))
        self.emit("closed", len(self.sales), self.next_hold - 1 - len(self.sales),
                  len(codes), gross, savings, gross - savings)
        self.audit(True)

    def order(self, row):
        require(len(row.parts) >= 2, 2, "arity")
        require(len(row.parts) <= 5, 6, "arity")
        lanes = []
        for pos in range(2, len(row.parts) + 1):
            lane = row.number(pos, 1, 4)
            require(lane not in lanes, pos, "duplicate")
            require(all(other != lane for other, _ in self.holds.values()), pos, "locked")
            lanes.append(lane)
        return lanes

    def saving(self, plan):
        return sum(self.rules[name][1] for name, _ in plan)

    def tag(self, lane):
        return (self.batch_no, lane, self.baskets[lane].rev, self.attempt[lane])

    def propose(self, lane, attempt):
        self.attempt[lane] = attempt
        plan = self.searches(self.baskets[lane], attempt > 1)
        self.proposed[lane] = plan
        gross = sum(self.prices[c] for c in self.baskets[lane].scans.values())
        self.emit("proposal", *self.tag(lane), self.saving(plan), gross - self.saving(plan))

    def begin(self, lanes):
        self.queue = lanes
        self.batch_no += 1
        self.started = False
        self.ready.clear()
        for lane in lanes:
            self.propose(lane, 1)

    def deliver(self, lane, tag):
        if lane not in self.queue or lane in self.ready or tag != self.tag(lane):
            self.emit("discard", *tag, "to", lane)
            return
        self.emit("deliver", *tag)
        self.started = True
        self.ready.add(lane)
        while self.queue and self.queue[0] in self.ready:
            first = self.queue[0]
            self.ready.remove(first)
            # Sequential fresh pricing, regardless of how the proposal was produced.
            plan = self.optimum(self.baskets[first], self.audit())
            if plan != self.proposed[first]:
                self.propose(first, 2)
                return
            self.queue.pop(0)
            self.show(self.baskets[first], plan)
            self.reserve(first, plan)

    def finish(self):
        while self.queue:
            first = self.queue[0]
            self.deliver(first, self.tag(first))

    def edit(self, row):
        lane = row.number(2, 1, 4)
        self.unlocked(lane)
        require(not self.queue or not self.started and lane not in self.queue, 2, "pending")
        return self.baskets[lane]

    def event(self, row):
        cmd = row.parts[0]
        require(not self.queue or cmd in {"scan", "void", "list", "eligible", "stock", "coupons",
                                          "deliver", "answer", "finish", "withdraw"}, 1, "busy")
        if cmd == "product":
            row.count(3)
            code, price = row.word(2), row.number(3, 1, 1000000)
            require(code not in self.prices, 2, "duplicate")
            require(len(self.prices) < 64, 2, "catalogue")
            self.prices[code] = price
        elif cmd in ("single", "pair"):
            n = 4 if cmd == "single" else 5
            if len(row.parts) == n + 1:
                count = row.number(n + 1, 0, 1000000)
            else:
                row.count(n)
                count = 1
            name = row.word(2)
            require(name not in self.rules, 2, "duplicate")
            require(len(self.rules) < 8, 2, "offers")
            codes = sorted(self.lookup(row, j) for j in range(3, n))
            off = row.number(n, 1, sum(self.prices[x] for x in codes))
            self.rules[name] = codes, off
            self.initial[name] = count
            self.serials[name] = []
        elif cmd in ("batch", "begin"):
            self.begin(self.order(row))
            if cmd == "batch":
                self.finish()
        elif cmd == "withdraw":
            row.count(2)
            lane = row.number(2, 1, 4)
            require(not self.queue or not self.started, 1, "busy")
            require(lane in self.queue, 2, "request")
            self.queue.remove(lane)
            self.emit("withdraw", self.batch_no, lane)
        elif cmd == "finish":
            row.count(1)
            self.finish()
        elif cmd in ("answer", "deliver"):
            row.count(6 if cmd == "answer" else 2)
            lane = row.number(2, 1, 4)
            if cmd == "answer":
                tag = (row.number(3, 1, 65536), row.number(4, 1, 4),
                       row.number(5, 0, 65536), row.number(6, 1, 65536))
            else:
                require(lane in self.queue, 2, "request")
                tag = self.tag(lane)
            self.deliver(lane, tag)
        elif cmd in ("fresh", "cached"):
            row.count(1)
            self.fresh = cmd == "fresh"
        elif cmd == "stats":
            row.count(1)
            for lane, b in self.baskets.items():
                self.emit("stats", lane, b.searches, b.states, b.hits, b.retries,
                          b.peak, len(b.memo))
        elif cmd == "coupons":
            row.count(1)
            self.coupons()
        elif cmd == "stock":
            row.count(1)
        elif cmd == "receipt":
            row.count(2)
            number = row.number(2, 1, 65536)
            require(number in self.sales, 2, "sale")
            lane, plan = self.sales[number]
            self.emit("sale", number, "lane", lane)
            self.show(self.archived[number], plan)
        elif cmd in ("sell", "cancel"):
            row.count(2)
            self.settle(row.number(2, 1, 65536), cmd == "sell")
        elif cmd in ("price", "hold"):
            row.count(2)
            b = self.baskets[row.number(2, 1, 4)]
            lane = row.number(2, 1, 4)
            self.unlocked(lane)
            plan = self.searches(b)
            self.show(b, plan)
            if cmd == "hold":
                self.reserve(lane, plan)
        elif cmd == "eligible":
            row.count(2)
            b = self.baskets[row.number(2, 1, 4)]
            for pair, count in sorted(Counter(combinations(sorted(b.scans.values()), 2)).items()):
                self.emit("pairs", *pair, count)
            for name, (_, off) in self.rules.items():
                for picks in self.matches(b, name):
                    self.emit("match", name, *picks, off)
        elif cmd == "scan":
            row.count(3)
            b = self.edit(row)
            code = self.lookup(row, 3)
            require(len(b.scans) < 10, 3, "full")
            b.scans[b.next] = code
            b.rev += 1
            b.memo.clear()
            self.emit("scan", b.next, "rev", b.rev)
            b.next += 1
        elif cmd == "void":
            row.count(3)
            b = self.edit(row)
            serial = row.number(3, 1, 65536)
            require(serial in b.scans, 3, "inactive")
            del b.scans[serial]
            b.rev += 1
            b.memo.clear()
            self.emit("void", serial, "rev", b.rev)
        elif cmd == "list":
            row.count(2)
            b = self.baskets[row.number(2, 1, 4)]
            for serial, code in b.scans.items():
                self.emit("unit", serial, code, self.prices[code])
            for code, count in sorted(Counter(b.scans.values()).items()):
                self.emit("quantity", code, count, count * self.prices[code])
            self.emit("sum", sum(self.prices[x] for x in b.scans.values()))
        else:
            raise Fault(1, "command")


def expected(script):
    lines = []

    def emit(*words):
        lines.append(" ".join(map(str, words)) + "\n")

    model = Model(emit)
    for i, line in enumerate(script.split("\n"), 1):
        try:
            row = Row(line.removesuffix("\r"))
            if row.parts == ["reset"]:
                model.close()
                model = Model(emit)
                continue
            elif row.parts:
                model.event(row)
            else:
                continue
        except Fault as err:
            emit("error", i, *err.args)
        model.audit(True)
    model.close()
    return "".join(lines)
