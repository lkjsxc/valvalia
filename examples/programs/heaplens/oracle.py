"""Independent set intersection, queue and shortest proof relaxation."""
from collections import defaultdict, deque
from itertools import combinations


def subsets(items):
    for length in range(len(items) + 1):
        for group in combinations(items, length):
            yield frozenset(group)


class Graph:
    def __init__(self, text):
        self.objects = {}
        self.roots = {}
        self.rules = {}
        self.rule_count = 0
        for line in text.splitlines():
            if not line.strip():
                continue
            op, k, *rest = line.split()
            self.rule_count += op in {"edge", "weak", "map"}
            if op == "object":
                self.objects[int(k)] = (int(rest[0]), rest[1])
            elif op == "root":
                self.roots[k] = int(rest[0])
            elif op == "map":
                a, b, dst = map(int, rest)
                self.rules[int(k)] = ((a, b), "", dst)
            elif op == "edge":
                a, field, b = rest
                self.rules[int(k)] = ((int(a),), field, int(b))

    def closed(self, initial):
        # Intersect every model, even those containing ungrounded cycles.
        live = set(self.objects)
        for candidate in subsets(self.objects):
            if initial <= candidate and all(
                not set(args) <= candidate or dst in candidate
                for args, _, dst in self.rules.values()
            ):
                live.intersection_update(candidate)
        return live

    def queue(self, initial):
        users = defaultdict(list)
        for args, _, dst in self.rules.values():
            for k in set(args):
                users[k].append((args, dst))
        live = set(initial)
        todo = deque(initial)
        while todo:
            for args, dst in users[todo.popleft()]:
                if dst not in live and all(k in live for k in args):
                    live.add(dst)
                    todo.append(dst)
        return live

    def answer(self, omit=()):
        initial = {v for k, v in self.roots.items() if k not in omit}
        live = self.closed(initial) if len(self.objects) <= 10 else self.queue(initial)
        depths = dict.fromkeys(initial, 0)
        while True:
            before = depths.copy()
            for args, _, dst in self.rules.values():
                distance = max(depths.get(k, float("inf")) for k in args) + 1
                if distance < depths.get(dst, float("inf")):
                    depths[dst] = distance
            if before == depths:
                break
        assert depths.keys() == live
        return depths

    def live(self, d):
        out = []
        classes = defaultdict(lambda: [0] * 4)
        for k, (size, name) in sorted(self.objects.items()):
            out.append(f"live {k} {d[k]}" if k in d else f"unreachable {k}")
            off = 0 if k in d else 2
            classes[name][off] += 1
            classes[name][off+1] += size
        for name, counts in sorted(classes.items()):
            out.append(f"class {name} " + " ".join(map(str, counts)))
        out.append("total " + " ".join(str(sum(col)) for col in zip(*classes.values())))
        return "\n".join(out) + "\n"

    def reasons(self, d, omit=()):
        proof = {}
        for name in sorted(self.roots):
            if name not in omit:
                proof.setdefault(self.roots[name], (f"root {name}", ()))
        for rule, (args, field, dst) in sorted(self.rules.items()):
            if all(k in d for k in args) and d[dst] == max(d[k] for k in args) + 1:
                line = (f"edge {rule} {args[0]} {field}" if field
                        else f"map {rule} {args[0]} {args[1]}")
                proof.setdefault(dst, (line, args))
        assert proof.keys() == d.keys()
        return proof

    def why(self, d, target):
        if target not in d:
            return f"no-proof {target}\n"
        proof = self.reasons(d)
        needed = {target}
        for k in sorted(d, key=d.get, reverse=True):
            if k in needed:
                needed.update(proof[k][1])
        return "".join(f"{d[k]} {k} {proof[k][0]}\n"
                       for k in sorted(needed, key=lambda k: (d[k], k)))

    def loss(self, omit):
        lost = self.answer().keys() - self.answer(omit).keys()
        return sorted(lost), sum(self.objects[k][0] for k in lost)

    def omitted(self, omit):
        ids, size = self.loss(omit)
        return f"lost {len(ids)} {size}\n" + "".join(f"freed {k}\n" for k in ids)

    def rank(self):
        scores = sorted((-self.loss([k])[1], k) for k in self.roots)
        return f"roots {len(scores)}\n" + "".join(
            f"rank {k} {-loss}\n" for loss, k in scores)

    def fields(self, d, omit=()):
        groups = {"root": [], "map": []}
        for k, (line, inputs) in self.reasons(d, omit).items():
            tag = ["root", "field " + line.split()[-1], "map"][len(inputs)]
            groups.setdefault(tag, []).append(self.objects[k][0])
        count = sum(len(s) for s in groups.values())
        size = sum(map(sum, groups.values()))
        assert (count, size) == (len(d), sum(self.objects[k][0] for k in d))
        keys = ["root", "map"] + sorted(set(groups) - {"root", "map"})
        return "".join(f"{key} {len(groups[key])} {sum(groups[key])}\n" for key in keys
                       ) + f"retained {count} {size}\n"

    def costs(self, d):
        rounds = max(d.values(), default=0) + 1
        visits = sum(len(d.keys() & set(args)) for args, _, _ in self.rules.values())
        return rounds, self.rule_count * rounds, visits

    def trace(self, omit):
        d = self.answer(omit)
        rounds, _, visits = self.costs(d)
        proof = self.reasons(d, omit)
        lines = [f"step {step}" for step in range(rounds + 1)]
        for k in sorted(d):
            lines[d[k]] += f" {k}={proof[k][0].split()[1]}"
        return "\n".join(lines) + f"\ncost {rounds} {visits}\n"

    def workers(self, omit=()):
        d = self.answer(omit)
        rounds, _, _ = self.costs(d)
        log = ""
        for depth in range(1, rounds + 1):
            log += f"batches {depth}"
            for w in range(4):
                delivered = set()
                fired = 0
                for rule, (args, _, _) in self.rules.items():
                    if rule % 4 == w:
                        delivered.update(k for k in args if d.get(k) == depth-1)
                        if set(args) <= d.keys() and max(d[k] for k in args) == depth-1:
                            fired += 1
                log += f" {w}={len(delivered)}/{fired}"
            log += "\n"
        return log + self.trace(omit)

    def limited(self, omit, limit):
        d = self.answer(omit)
        steps, _, _ = self.costs(d)
        if limit < steps:
            return f"unfinished {limit}\n"
        return (f"complete {steps}\n" + self.trace(omit) + self.live(d)
                + self.fields(d, omit) + self.omitted(omit))
