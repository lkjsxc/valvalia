"""Reference from accepted reports. Each log starts a new serial namespace."""
import re

OPS = "launch stop continue exit interrupt fg bg wait".split()


def parse(line):
    def require(ok, field, reason):
        if not ok:
            raise ValueError(f"error {field} {reason}")

    def num(i, high=999, low=1):
        # A range violation wins at the first digit outside the domain.
        for n in range(1, len(w[i]) + 1):
            require(w[i][:n].isdigit(), i + 1, "number")
            require(int(w[i][:n]) <= high, i + 1, "range")
        require(int(w[i]) >= low, i + 1, "range")
        return int(w[i])

    require(len(line.encode()) <= 256, 1, "length")
    require(re.fullmatch(r"[ -~]*", line), 1, "ascii")
    w = line.split()
    require(w and w[0] in OPS, 1, "command")
    op = w[0]
    if op == "launch":
        require(5 <= len(w) <= 36, 5, "members")
        j = num(1)
        require(re.fullmatch(r"[a-zA-Z0-9_-]{1,24}", w[2]), 3, "name")
        require(w[3] in ("fg", "bg"), 4, "mode")
        ids = []
        for i in range(4, len(w)):
            p = num(i)
            require(p not in ids, i + 1, "duplicate")
            ids.append(p)
        return op, j, w[2], w[3], ids
    size = dict(stop=4, **{"continue": 4, "exit": 5, "interrupt": 1}).get(op, 3)
    require(len(w) == size, 1, "arity")
    return (op, num(1) if size > 1 else 0, num(2, 64) if size > 1 else 0,
            num(3) if size > 3 else 0, num(4, 255, 0) if size > 4 else 0)


class Job:
    def __init__(self, serial, ids, at):
        self.changed = at
        self.serial = serial
        self.history = {pid: [] for pid in ids}

    def state(self, pid):
        past = self.history[pid]
        if not past:
            return "R"
        at, op, status = past[-1]
        return {"stop": "S", "continue": "R", "exit": str(status)}[op]

    def kind(self):
        states = {self.state(pid) for pid in self.history}
        return "running" if "R" in states else "stopped" if "S" in states else "done"

    def snapshot(self):
        states = [self.state(pid) for pid in self.history]
        r = states.count("R")
        prefix = f" {self.kind()}:{self.changed} {r}/{r+states.count('S')}"
        return prefix + "".join(f" {pid}:{self.state(pid)}" for pid in self.history)


class Model:
    def __init__(self):
        self.jobs = {}
        self.serial = 0

    def apply(self, at, line):
        try:
            op, j, s, p, x = parse(line)
        except ValueError as fault:
            return str(fault)
        if op == "launch":
            if j in self.jobs:
                return "busy"
            if len(self.jobs) >= 2:
                return "full"
            if self.serial == 64:
                return "serial"
            self.serial += 1
            self.jobs[j] = Job(self.serial, x, at)
            return f"launch {j}@{self.serial} {s} {p} {x}"
        if op in ("stop", "continue", "exit"):
            if j not in self.jobs:
                return "unknown"
            job = self.jobs[j]
            if job.serial != s:
                return "stale"
            if p not in job.history:
                return "member"
            allowed = {"R": ["stop", "exit"], "S": ["continue", "exit"]}
            if op not in allowed.get(job.state(p), []):
                return "transition"
            before = job.kind()
            job.history[p].append((at, op, x))
            if job.kind() != before:
                job.changed = at
            return f"report {OPS.index(op)+1} {j}@{s} {p}"
        return f"op {OPS.index(op)+1} {j}@{s} {p} {x}"

    def replay(self, lines):
        for at, line in enumerate(lines, 1):
            result = self.apply(at, line)
            snapshot = "".join(f" | {j}@{job.serial}{job.snapshot()}"
                               for j, job in self.jobs.items())
            yield f"{at} {result}{snapshot}"
        yield "."


def expected(logs):
    return "".join(line + "\n" for log in logs for line in Model().replay(log)).encode()
