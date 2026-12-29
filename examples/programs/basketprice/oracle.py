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


class Model:
    def __init__(self, emit):
        self.emit = emit
        self.prices = {}
        self.rules = {}
        self.baskets = {1: Basket()}

    def lookup(self, row, pos):
        code = row.word(pos)
        require(code in self.prices, pos, "unknown")
        return code

    def matches(self, b, name):
        codes, off = self.rules[name]
        for picks in combinations(b.scans, len(codes)):
            if sorted(b.scans[i] for i in picks) == codes:
                yield picks

    def optimum(self, b, available):
        plans = [(0, (), set())]
        for name in sorted(available):
            off = self.rules[name][1]
            matches = list(self.matches(b, name))
            plans += [(cost - off, plan + ((name, picks),), used.union(picks))
                      for cost, plan, used in plans for picks in matches
                      if used.isdisjoint(picks)]
        plans.sort(key=lambda p: p[:2])
        return plans[0][1]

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

    def event(self, row):
        cmd = row.parts[0]
        if cmd == "product":
            row.count(3)
            code, price = row.word(2), row.number(3, 1, 1000000)
            require(code not in self.prices, 2, "duplicate")
            require(len(self.prices) < 64, 2, "catalogue")
            self.prices[code] = price
        elif cmd in ("single", "pair"):
            n = 4 if cmd == "single" else 5
            row.count(n)
            name = row.word(2)
            require(name not in self.rules, 2, "duplicate")
            require(len(self.rules) < 8, 2, "offers")
            codes = sorted(self.lookup(row, j) for j in range(3, n))
            off = row.number(n, 1, sum(self.prices[x] for x in codes))
            self.rules[name] = codes, off
        elif cmd == "price":
            row.count(2)
            b = self.baskets[row.number(2, 1, 1)]
            self.show(b, self.optimum(b, self.rules))
        elif cmd == "eligible":
            row.count(2)
            b = self.baskets[row.number(2, 1, 1)]
            for pair, count in sorted(Counter(combinations(sorted(b.scans.values()), 2)).items()):
                self.emit("pairs", *pair, count)
            for name, (_, off) in self.rules.items():
                for picks in self.matches(b, name):
                    self.emit("match", name, *picks, off)
        elif cmd == "scan":
            row.count(3)
            b = self.baskets[row.number(2, 1, 1)]
            code = self.lookup(row, 3)
            require(len(b.scans) < 10, 3, "full")
            b.scans[b.next] = code
            b.rev += 1
            self.emit("scan", b.next, "rev", b.rev)
            b.next += 1
        elif cmd == "void":
            row.count(3)
            b = self.baskets[row.number(2, 1, 1)]
            serial = row.number(3, 1, 65536)
            require(serial in b.scans, 3, "inactive")
            del b.scans[serial]
            b.rev += 1
            self.emit("void", serial, "rev", b.rev)
        elif cmd == "list":
            row.count(2)
            b = self.baskets[row.number(2, 1, 1)]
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
                model = Model(emit)
            elif row.parts:
                model.event(row)
        except Fault as err:
            emit("error", i, *err.args)
    return "".join(lines)
