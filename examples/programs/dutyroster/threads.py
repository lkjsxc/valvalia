"""Independent inventories and proposals, plus native scheduling observations."""
from pathlib import Path
import re
import subprocess
import time

from check import GRANTS, HERE, compare, execute
from oracle import lines, resolve, show, spans


def label(key):
    return f"{key[0]}.{key[1]}"


def interval(value):
    return "-" if value is None else f"{value[0]}..{value[1]}"


def entry(start, duration):
    return None if start is None else (start, start + duration)


def present(rows):
    return {key: duty for key, duty in rows.items() if duty is not None}


class Roster:
    """No maintained starts. Re-expand the base and exceptions on every read."""

    def __init__(self, order):
        self.commands = ["reset", "zone Shift 0", "change Shift 120 60"]
        self.answers = []
        self.teams = ["Red", "Blue", "Green", "Gold"]
        self.people = {7: "Ray", 3: "Bo", 9: "Kai", 5: "Ray", 2: "Zoe"}
        self.definitions = {}
        self.changes = {}
        self.serial = 0
        self.series(7, 0, 0, 60, 2)
        self.series(3, 1, 60, 60, 1)
        self.series(9, 2, 140, 30, 2)
        # Reorder existing slots and then append one more worker.
        self.commands.append(f"order {order}")
        self.series(5, 3, 240, 90, 1)
        self.series(2, 0, 300, 30, 1)
        self.commands += ["verify", "trace"]

    def series(self, number, team, start, length, count):
        h, m = divmod(start, 60)
        self.commands.append(f"series {number} {self.teams[team]} {self.people[number]} "
                             f"Shift 0 {h:02}:{m:02} {length} earlier daily {count}")
        self.definitions[number] = team, start, length, count

    def rebuild(self, changes):
        rows = {}
        for number, (_, minute, duration, count) in self.definitions.items():
            for ordinal in range(count):
                key = number, ordinal
                local = minute + ordinal * 1440
                if key in changes:
                    local = changes[key]
                start = None if local is None else resolve(local, 0, [(120, 60)], False)
                rows[key] = entry(start, duration)
        return rows

    def team(self, key):
        return self.definitions[key[0]][0]

    def inspect(self):
        base = self.rebuild({})
        rows = self.rebuild(self.changes)
        self.commands += ["inventory", "read 0 120", "show 0 120", "list"]
        for team in range(4):
            self.answers.append(f"live {self.serial} {team}")
            keys = sorted(key for key in rows if self.team(key) == team)
            for key in keys:
                kind = "base" if key not in self.changes else (
                    "cancel" if self.changes[key] is None else "move")
                self.answers.append(f"row {label(key)} {interval(base[key])} {kind} {interval(rows[key])}")
            for a, b, key in sorted((*rows[k], k) for k in keys if rows[k]):
                self.answers.append(f"start {a} {b} {label(key)}")
        self.answers += show(present(rows), self.people, 0, 120) * 2
        for key, value in rows.items():
            status = "cancelled" if key in self.changes else "skip"
            if value:
                status = f"{value[0]} {value[1]}"
            self.answers.append(f"duty {label(key)} {self.teams[self.team(key)]} "
                                f"{self.people[key[0]]} {status}")

    def proposal(self, old, new, touched, bad):
        for team in reversed(range(4)):
            tokens = [f"proposal {self.serial} {team}"]
            for prefix, rows in (("-", old), ("+", new)):
                for key in touched:
                    if self.team(key) == team and rows[key]:
                        tokens.append(f"{prefix}{label(key)}@{interval(rows[key])}")
            for key in sorted(present(old), key=lambda k: (old[k][0], k)):
                if (key not in touched and self.team(key) == team
                        and old[key][0] < 120 and old[key][1] > 0):
                    tokens.append(f"={label(key)}@{interval(old[key])}")
            tokens.extend(f"!{i}" for i, key in bad if self.team(key) == team)
            self.answers.append(" ".join(tokens))

    def batch(self, edits, lose=False, preview=False):
        self.commands.append("batch 0 120")
        self.serial += 1
        trial = self.changes.copy()
        touched, bad = [], []
        for position, (key, target) in enumerate(edits, 1):
            args = f"{key[0]} {key[1]}"
            if target is None:
                self.commands.append(f"cancel {args}")
                trial[key] = None
            elif target == "restore":
                self.commands.append(f"restore {args}")
                trial.pop(key, None)
            else:
                day, clock = divmod(target, 1440)
                h, m = divmod(clock, 60)
                self.commands.append(f"move {args} {day} {h:02}:{m:02} earlier")
                if resolve(target, 0, [(120, 60)], False) is None:
                    bad.append((position, key))
                    continue
                trial[key] = target
            touched.append(key)
        self.commands.append("lose" if lose else "hold" if preview else "end")
        old, new = self.rebuild(self.changes), self.rebuild(trial)
        gaps = [(a, b) for a, b, keys in spans(present(new), 0, 120) if not keys]
        if lose:
            self.answers.append(f"lost {self.serial} replies 4 pending 4")
            result = f"cancelled {self.serial}"
        else:
            self.proposal(old, new, touched, bad)
            if bad:
                result = f"reject edit {bad[0][0]} missing-time"
            elif gaps:
                result = f"reject gap {gaps[0][0]} {gaps[0][1]}"
            else:
                result = "commit"
                self.changes = trial
        if preview:
            self.answers.append(f"held {self.serial}")
            self.commands.extend(["preview", "decide"])
            self.answers.append(f"current {self.serial}")
            self.answers += show(present(old), self.people, 0, 120)
            if not bad:
                self.answers.append(f"proposed {self.serial}")
                self.answers += show(present(new), self.people, 0, 120)
            self.answers.append("would " + result)
        decision = "commit" if result == "commit" else "discard"
        self.answers += [f"ack {self.serial} {team} {decision}" for team in range(4)]
        self.answers.append(result)
        self.inspect()


def scenario(order):
    book = Roster(order)
    book.inspect()
    book.batch([((7, 0), 30), ((3, 0), 90), ((5, 0), None)], preview=True)
    book.batch([((7, 0), 125), ((3, 0), 150)], preview=True)
    book.batch([((7, 1), None), ((3, 0), None)])
    # Losing the proposals of a valid exchange leaves four workers pending.
    exchange = [((3, 0), 0), ((7, 0), 60), ((9, 0), 60)]
    book.batch(exchange, lose=True)
    book.batch(exchange, preview=True)
    book.batch([((7, 1), 3900), ((5, 0), None), ((9, 0), "restore")])
    book.commands.append("reset")
    return lines(book.commands), lines(book.answers)


def sample(image, tmp, width):
    # Redirect both streams so the child can never block on a pipe while
    # the parent is sampling. Count Linux tasks including the main thread.
    commands = ["zone Z 0", "order reverse"]
    for i in range(4):
        commands.append(f"series {i+1} T{i} P{i} Z 0 00:00 60 earlier daily 14")
    commands += ["batch 0 60", "restore 1 0", "end", "read 0 60"] * 500
    output = ["commit", "span 0 60 1.0=P0 2.0=P1 3.0=P2 4.0=P3", "totals 0 0 60"] * 500
    source, sink = Path(tmp) / "sample.in", Path(tmp) / "sample.out"
    source.write_bytes(lines(commands))
    peak = samples = status_peak = 0
    with source.open("rb") as stdin, sink.open("wb") as stdout:
        child = subprocess.Popen([image], stdin=stdin, stdout=stdout)
        try:
            tasks = Path(f"/proc/{child.pid}/task")
            deadline = time.monotonic() + 60
            while child.poll() is None:
                if time.monotonic() > deadline:
                    raise SystemExit("native sampling deadline")
                try:
                    status = (tasks.parent / "status").read_text()
                    match = re.search(r"^Threads:\s+(\d+)$", status, re.M)
                    if match:
                        status_peak = max(status_peak, int(match[1]))
                    peak = max(peak, len(list(tasks.iterdir())))
                    samples += 1
                except (FileNotFoundError, ProcessLookupError):
                    break
                time.sleep(0.0002)
            if child.wait(timeout=5) or not samples:
                raise SystemExit("no successful native sample")
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
    compare(f"native sample width {width}", sink.read_bytes(), lines(output))
    print(f"grant {width} observations {samples} peak tasks {peak} peak Threads {status_peak}", flush=True)


def exercise(engine, tmp, compiler, flags, rust):
    ir = Path(tmp) / "passes.vvair"
    execute([compiler, "ir", HERE / "main.vva", *flags, "-o", ir])
    bodies = []
    for line in ir.read_text().splitlines():
        if line.startswith("fn "):
            header = line
        if re.fullmatch(r"@\S+ par", line) and "slice::visit_chunks<" in header:
            bodies.append(header)
    if len(set(bodies)) < 3:
        raise SystemExit(f"missing paired calls in {bodies}")
    print("paired chunk bodies", len(set(bodies)), flush=True)
    serial, expected = scenario("serial")
    forward, a = scenario("forward")
    reverse, b = scenario("reverse")
    assert expected == a == b
    data = serial + forward + reverse
    compare("Rust serial and scoped orders", execute([rust], data), expected * 3)
    for width in (1, 2, 4):
        grants = [*GRANTS, "--grant", f"threads={width}"]
        if engine == "native":
            image = Path(tmp) / f"threads-{width}"
            execute([compiler, "build", ir, *flags, *grants, "-o", image])
            command = [image]
        else:
            command = [compiler, "run", ir, *flags, "--engine", engine, *grants]
        compare(f"{engine} width {width} serial/forward/reverse",
                execute(command, data), expected * 3)
        if engine == "native":
            sample(image, tmp, width)
