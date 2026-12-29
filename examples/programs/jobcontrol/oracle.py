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
    if w and w[0] in ("why-wait", "why-interrupt"):
        w[0] = w[0][4:]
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
    def __init__(self, serial, ids, at, name, number):
        self.start, self.number = at, number
        self.name = name
        self.changed = at
        self.serial = serial
        self.history = {pid: [] for pid in ids}

    def state(self, pid, through=513):
        past = [e for e in self.history[pid] if e[0] <= through]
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
        self.closed = []
        self.serial = 0
        self.takeover = None

    def terminal(self, at):
        if not self.takeover:
            return 0, 0
        start, job = self.takeover
        for t in range(start, at + 1):
            if all(job.state(pid, t) != "R" for pid in job.history):
                return 0, t
        return job.serial, start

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
            if p == "fg" and self.terminal(at)[0]:
                return "occupied"
            self.serial += 1
            self.jobs[j] = Job(self.serial, x, at, s, j)
            if p == "fg":
                self.takeover = at, self.jobs[j]
            names = sorted(job.name for job in self.jobs.values())
            first = f" first={names[0]}" if len(names) == 2 else ""
            return f"launch {j}@{self.serial} {s} {p} {x}{first}"
        if op == "interrupt":
            owner, _ = self.terminal(at)
            ids = [pid for job in self.jobs.values() if job.serial == owner
                   for pid in job.history if job.state(pid) in ("R", "S")]
            return f"deliver {ids}"
        if j not in self.jobs:
            return "unknown"
        job = self.jobs[j]
        if job.serial != s:
            return "stale"
        if op == "wait":
            if job.kind() != "done":
                return "pending"
            self.closed.append(s)
            del self.jobs[j]
            return f"wait {j}@{s} {job.state(next(reversed(job.history)))} closed={job.name}"
        if op in ("fg", "bg"):
            if job.kind() == "done":
                return "finished"
            if op == "fg" and self.terminal(at)[0]:
                return "occupied"
            if op == "bg" and job.kind() != "stopped":
                return "active"
            stopped = [pid for pid in job.history if job.state(pid) == "S"]
            if job.kind() == "stopped":
                job.changed = at
            for pid in stopped:
                job.history[pid].append((at, "continue", 0))
            if op == "fg":
                self.takeover = at, job
            return f"resume {OPS.index(op)+1} {stopped}"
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


    def why(self, at, line):
        if not line.lstrip().startswith("why-"):
            return ""
        try:
            op, j, serial, _, _ = parse(line)
        except ValueError:
            return ""
        if op == "wait":
            job = self.jobs.get(j)
            if not job or job.serial != serial:
                return " cause=none"
        else:
            if not self.takeover:
                return " cause=none"
            _, job = self.takeover
            owner, change = self.terminal(at)
            if not owner:
                at = change
        changes = sorted({t for events in job.history.values() for t, _, _ in events if t <= at})
        first = 0
        for t in range(job.start, at + 1):
            states = [job.state(pid, t) for pid in job.history]
            whole = "R" if "R" in states else "S" if "S" in states else "D"
            last = states[-1] if states[-1] in ("R", "S") else "D"
            if whole != last:
                first = t
                break
        basis = [max((t for t, _, _ in events if t <= at), default=job.start)
                 for events in job.history.values()]
        return (f" cause={job.number}@{job.serial} launch={job.start}"
                f" changes={changes} diverged={first} basis={basis}")

    def replay(self, lines):
        for at, line in enumerate(lines, 1):
            proof = self.why(at, line)
            result = self.apply(at, line) + proof
            snapshot = "".join(f" | {j}@{job.serial}{job.snapshot()}"
                               for j, job in self.jobs.items())
            owner, changed = self.terminal(at)
            yield f"{at} {result} tty={owner}:{changed}{snapshot}"
        self.closed.extend(job.serial for job in self.jobs.values())
        assert sorted(self.closed) == list(range(1, self.serial + 1))
        yield "unwaited" + "".join(f" {j}@{job.serial}={job.name}" for j, job in self.jobs.items())
        yield "."


def expected(logs):
    return "".join(line + "\n" for log in logs for line in Model().replay(log)).encode()
