"""Derive the granted interval anew from surviving requests."""
from itertools import takewhile


def granted(queue):
    if queue and queue[0][1] == "W":
        return queue[:1]
    return list(takewhile(lambda item: item[1] == "R", queue))


class Model:
    def __init__(self):
        self.prior = set()
        self.starts = []
        self.active = set()
        self.labels = {}
        self.requests = {}

    def apply(self, at, op, who, name, mode):
        if op == "begin":
            if who in self.starts:
                raise ValueError("repeat")
            if len(self.starts) == 24:
                raise ValueError("transactions")
            self.starts.append(who)
            self.active.add(who)
            return f"begin {who} {len(self.starts)}"
        if op == "resolve":
            cyclic = {v for members, _, _ in components(edges(self.requests)) for v in members}
            if not cyclic:
                return "none"
            who = max(cyclic, key=self.starts.index)
            self.apply(at, "cancel", who, "", "")
            return f"victim {who}"
        if who not in self.active:
            raise ValueError("inactive")
        if op != "cancel":
            for q in self.requests.values():
                if any(x[0] == who for x in q[len(granted(q)):]):
                    raise ValueError("waiting")
        if op == "request":
            key = name.lower()
            q = self.requests.get(key, [])
            if any(x[0] == who for x in q):
                raise ValueError("held")
            if len(q) >= 16:
                raise ValueError("queue")
            if key not in self.requests and len(self.requests) == 32:
                raise ValueError("resources")
            self.labels.setdefault(key, name)
            self.requests.setdefault(key, q).append((who, mode, at))
            state = "hold" if q[-1] in granted(q) else "wait"
            return f"{state} {who} {self.labels[key]}"
        self.active.remove(who)
        for key, q in self.requests.items():
            self.requests[key] = [r for r in q if r[0] != who]
        return f"{op} {who}"

    def report(self):
        log, state, now = [], [], set()
        for key, q in sorted(self.requests.items()):
            if not q:
                continue
            name = self.labels[key]
            prefix = granted(q)
            row = ["queue", name]
            for r in q:
                text = ticket(r)
                if r in prefix:
                    now.add(r)
                    if r not in self.prior:
                        log.append(f"grant {name} {text}\n")
                row.append(("+" if r in prefix else "-") + text)
            state.append(" ".join(row) + "\n")
        self.prior = now
        graph = list(edges(self.requests))
        state.extend(f"edge {evidence(self.labels, e)}\n" for e in graph)
        return log + state + list(group_lines(graph, self.labels))


def ticket(r):
    return f"{r[0]}{r[1]}@{r[2]}"


def edges(rows):
    for key, queue in sorted(rows.items()):
        holds = granted(queue)
        for r in queue[len(holds):]:
            for earlier in queue[:queue.index(r)]:
                if "W" in (earlier[1], r[1]):
                    yield key, r, earlier, earlier in holds


def evidence(labels, edge):
    key, r, blocker, holds = edge
    state = "holder" if holds else "waiter"
    return f"{labels[key]} {ticket(r)} {state} {ticket(blocker)}"


def components(graph):
    # Enumerate each simple cycle once from its smallest vertex.
    arcs = {(a[0], b[0]): e for e in graph for _, a, b, _ in [e]}
    loops = []

    def walk(path):
        for u, v in arcs:
            if path[-1] != u:
                continue
            if v == path[0]:
                loops.append(path)
            elif v > path[0] and v not in path:
                walk(path + [v])

    for root in {a for a, b in arcs}:
        walk([root])
    # Intersecting cycles are in the same maximal group.
    groups = []
    for path in loops:
        members = set(path)
        for old in groups.copy():
            if members & old:
                members.update(old)
                groups.remove(old)
        groups.append(members)
    for members in sorted(groups, key=min):
        root = min(members)
        rotated = [p[p.index(root):] + p[:p.index(root)] for p in loops if root in p]
        cycle = min(rotated, key=lambda p: (len(p), p)) + [root]
        yield sorted(members), cycle, [arcs[pair] for pair in zip(cycle, cycle[1:])]


def group_lines(graph, labels):
    for members, path, proof in components(graph):
        yield "group " + " ".join(map(str, members)) + "\n"
        yield "cycle " + " ".join(map(str, path)) + "\n"
        for e in proof:
            yield f"via {evidence(labels, e)}\n"


def challenge(before, model):
    changed = [k for k, q in sorted(model.requests.items()) if before.get(k) != q]
    text = "reject partial duplicate stale command revision slot idle"
    if changed:
        key = min(changed, key=lambda k: sum(k.encode()) % 2)
        queue = model.requests[key]
        text += " keys key version row origin"
        if queue:
            text += " queue since"
        text += " prefix"
        if len(granted(queue)) < len(queue):
            text += " edges"
        if set(granted(queue)) - model.prior:
            text += " grants"
        text += " coverage"
    text += "\n"
    old, new = list(edges(before)), list(edges(model.requests))
    for key in sorted(changed, key=lambda k: sum(k.encode()) % 2):
        slot = sum(key.encode()) % 2
        for item in granted(model.requests[key]):
            if item not in model.prior:
                text += f"late {slot} missed grant {model.labels[key]} {ticket(item)}\n"
        for kind, left, right in [("stale", old, new), ("missed", new, old)]:
            for edge in left:
                if edge[0] == key and edge not in right:
                    text += f"late {slot} {kind} edge {evidence(model.labels, edge)}\n"
    return text


def watch(model, who, at, last):
    now = {}
    text = ""
    for key, q in sorted(model.requests.items()):
        name = model.labels[key]
        holds = granted(q)
        for i, r in enumerate(q):
            if r[0] != who:
                continue
            now[r] = name, r in holds
            role = "holds" if r in holds else "waits"
            text += f"watch {at} {role} {name} {ticket(r)} place {i+1}\n"
            if r not in holds and r[1] == q[0][1] == "R":
                writer = next(x for x in q[:i] if x[1] == "W")
                text += f"behind {at} {name} {ticket(r)} writer {ticket(writer)} needs"
                text += "".join(" " + ticket(x) for x in holds) + "\n"
    for r, (name, held) in last.items():
        if r not in now:
            role = "release" if held else "withdraw"
            text += f"watch {at} {role} {name} {ticket(r)}\n"
    for group, path, _ in components(edges(model.requests)):
        if who in group:
            step = path.index(who) + 1 if who in path else 0
            text += f"member {at} {who} root {group[0]} rank {group.index(who)+1} step {step}\n"
    return now, text
