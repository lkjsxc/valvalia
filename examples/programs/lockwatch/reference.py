"""Derive the granted interval anew from surviving requests."""
from itertools import takewhile


def granted(queue):
    if queue and queue[0][1] == "W":
        return queue[:1]
    return list(takewhile(lambda item: item[1] == "R", queue))


class Model:
    def __init__(self):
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
            return "none"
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
