"""Compare the actual entry's complete byte stream with independent prefix replays."""
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
import argparse
import os
import shutil
import subprocess
import tempfile

HERE = Path("examples/programs/buildinbox")
CASES = HERE / "cases"


@dataclass
class Attempt:
    number: int
    lines: Counter = field(default_factory=Counter)
    status: int | None = None
    failed_at: int = 0
    seen: bool = False


class Model:
    def __init__(self, text):
        declarations, events = text.split("--\n")
        self.time = {}
        self.parents = {}
        for row in declarations.splitlines():
            name, time, *parents = row.split()
            self.time[name] = int(time)
            self.parents[name] = set(parents)
        self.names = list(self.time)
        self.events = events.splitlines()
        self.paths = {n: list(self.walk(n)) for n in self.names}

    def walk(self, root):
        """Enumerate every nonempty path prefix, including the root alone."""
        yield (root,)
        for n in self.names:
            if root in self.parents[n]:
                for tail in self.walk(n):
                    yield (root, *tail)

    def mask(self, names):
        return sum(2 ** self.names.index(n) for n in names)

    def metrics(self, n, waiting, success):
        def runnable(done):
            return {x for x in waiting if self.parents[x] <= done}

        released = runnable(success | {n}) - runnable(success)
        paths = self.paths[n]
        length = max(sum(self.time[x] for x in path) for path in paths)
        descendants = {p[-1] for p in paths if len(p) > 1}
        blocked = {p[-1] for p in paths if len(p) > 1 and set(p[1:]) <= waiting}
        return length, descendants, blocked, released

    def prefix(self, stop, mutant):
        # Start from an empty dictionary every time. IDs are task-local and
        # no handle, queue or cached priority is shared with the implementation.
        live = {}
        issued = set()
        late_lines = late_exits = 0
        for i, row in enumerate(self.events[:stop], 1):
            op, *args = row.split(" ", 3)
            waiting = set(self.names) - live.keys()
            success = {n for n, a in live.items() if a.status == 0}
            pick = "- 0"
            if op == "next":
                def priority(n):
                    length, all_deps, _, released = self.metrics(n, waiting, success)
                    count = len(all_deps if mutant else released)
                    return -count, -length, live[n].failed_at, self.names.index(n)

                choices = [n for n, a in live.items() if a.failed_at and not a.seen]
                if choices:
                    n = min(choices, key=priority)
                    live[n].seen = True
                    pick = f"{n} {live[n].number}"
                continue
            if op == "inspect":
                continue
            n, raw, *payload = args
            number = int(raw)
            old = live.get(n)
            if op in ("start", "retry"):
                reason = None
                if op == "retry" and not (old and old.failed_at):
                    reason = "retry_state"
                elif not self.parents[n] <= success:
                    reason = "prerequisites"
                elif (n, number) in issued:
                    reason = "reused_id"
                if reason:
                    assert i == stop
                    return [f"error {len(self.names) + 1 + i} {reason}"]
                issued.add((n, number))
                live[n] = Attempt(number)
            elif not old or old.number != number or old.status is not None:
                late_lines += op == "line"
                late_exits += op == "exit"
            elif op == "line":
                old.lines[tuple(payload[0].split(" ", 4))] += 1
            else:
                assert op == "exit"
                old.status = int(payload[0])
                if old.status:
                    old.failed_at = i

        waiting = set(self.names) - live.keys()
        success = {n for n, a in live.items() if a.status == 0}
        failures = [n for n in self.names if n in live and live[n].failed_at]
        rows = [f"event {stop} {self.mask(waiting)} {self.mask(success)} "
                f"{late_lines} {late_exits} {pick}"]
        for n in failures:
            a = live[n]
            length, downstream, blocked, ready = self.metrics(n, waiting, success)
            rows.append(f"failure {n} {a.number} {a.status} {a.failed_at} "
                        f"{str(a.seen).lower()} {length} {self.mask(downstream)} "
                        f"{self.mask(blocked)} {self.mask(ready)} {len(ready)} "
                        f"{a.lines.total()} {len(a.lines)}")
            for key, count in a.lines.items():
                rows.append(f"group {count} {' '.join(key)}")
        if op == "inspect":
            runnable = set()
            for n in self.names:
                if n in waiting:
                    missing = self.parents[n] - success
                    if not missing:
                        runnable.add(n)
                    rows.append(f"task {n} 0 waiting {self.mask(missing)} 0 0")
                else:
                    a = live[n]
                    state = ("failed" if n in failures else
                             "succeeded" if n in success else "running")
                    rows.append(f"task {n} {a.number} {state} 0 {a.lines.total()} {len(a.lines)}")
            pending = sum(not live[n].seen for n in failures)
            running = len(live) - len(success) - len(failures)
            rows.append(f"totals {len(waiting)} {running} {len(success)} "
                        f"{len(failures)} {pending} {self.mask(runnable)}")
        return rows

    def output(self, mutant=False):
        return "".join(row + "\n" for i in range(1, len(self.events) + 1)
                       for row in self.prefix(i, mutant))


def cases():
    yield "demo", (HERE / "demo.txt").read_text(), None
    for name in ("diamond", "replacement", "priority", "paths"):
        yield name, (CASES / f"{name}.txt").read_text(), None
    yield "prerequisites", "A 1\nB 2 A\n--\nstart A 1\nstart B 1\n", None
    yield "retry", "A 1\n--\nstart A 1\nexit A 1 0\nretry A 2\n", None
    chain = "T0 1000000\n" + "".join(f"T{i} 1000000 T{i-1}\n" for i in range(1, 16))
    events = ["start T0 1", "exit T0 1 255", "retry T0 2"]
    events += ["line T0 2 f 1 1 E duplicate"] * 250
    events += ["exit T0 2 3", "next", "inspect"]
    assert len(events) == 256
    yield "limits", chain + "--\n" + "\n".join(events) + "\n", None
    yield "unknown", (CASES / "invalid.txt").read_text(), "error 6 unknown_task\n"
    yield "forward", "A 1 B\nB 1\n--\ninspect\n", "error 1 dependency\n"
    yield "duration", "A 0\n--\ninspect\n", "error 1 duration\n"
    yield "task_limit", chain + "Z 1\n--\ninspect\n", "error 17 task_limit\n"
    yield "event_limit", "A 1\n--\n" + "next\n" * 257, "error 259 event_limit\n"
    yield "column", "A 1\n--\nstart A 1\nline A 1 f 1 0 E x\n", "error 4 diagnostic\n"


def compare(label, got, expected):
    if got != expected:
        from difflib import unified_diff
        diff = unified_diff(expected.splitlines(True), got.splitlines(True), "oracle", label)
        raise AssertionError("".join(diff)[:1500])


def execute(entry, engine, data, grants=("input", "out")):
    command = [os.environ["VALVALIA_COMPILER"], "run", str(entry), "--engine", engine]
    for name in grants:
        command.extend(["--grant", name])
    result = subprocess.run(command, input=data.encode(), capture_output=True, timeout=180)
    if result.returncode or result.stderr:
        raise RuntimeError(f"{entry} exit {result.returncode} {result.stderr.decode()[:1500]}")
    return result.stdout.decode()


def scratch(root, name):
    folder = root / name
    folder.mkdir()
    for src in HERE.glob("*.vva"):
        shutil.copy(src, folder)
    return folder / "main.vva"


def mutation(root, engine, original):
    entry = scratch(root, "mutant")
    rank = entry.with_name("rank.vva")
    source = rank.read_text()
    old = "releases: released.count_ones(),"
    assert source.count(old) == 1
    rank.write_text(source.replace(old, "releases: node.downstream.count_ones(),"))
    data = (HERE / "demo.txt").read_text()
    got = execute(entry, engine, data)
    compare("mutant", got, Model(data).output(mutant=True))
    assert "event 7 120 0 0 0 C 1\n" in original
    assert "event 7 120 0 0 0 A 1\n" in got
    print("demo event 7 selected C 1, descendant mutant selected A 1")


def brands(root, engine):
    entry = scratch(root, "brands")
    legal = (CASES / "brand.vva").read_text()
    entry.write_text(legal)
    compare("legal", execute(entry, engine, "", ("out",)), "17\n")
    foreign = legal.replace("current.candidate", "scratch.candidate")
    assert foreign != legal
    entry.write_text(foreign)
    result = subprocess.run([os.environ["VALVALIA_COMPILER"], "check", str(entry)],
                            capture_output=True, text=True, timeout=180)
    reason = f"{entry}:20:19: E_BRAND foreign arena handle"
    assert result.returncode == 1 and reason in result.stderr, result
    assert "through `registry::Registry::resolve`" in result.stderr
    print("legal handle 17, scratch handle refused at 20:19 E_BRAND")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=("interpreter", "native"))
    engine = parser.parse_args().engine
    suite = list(cases())
    expected = len(suite) + 3
    completed = snapshots = rows = 0
    condition = "failed"
    reason = "setup"
    try:
        for label, data, fixed in suite:
            reason = label
            oracle = fixed if fixed is not None else Model(data).output()
            got = execute(HERE / "main.vva", engine, data)
            compare(label, got, oracle)
            if label == "demo":
                original = got
            snapshots += sum(line.startswith("event ") for line in got.splitlines())
            rows += len(got.splitlines())
            completed += 1
        Path("target").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir="target") as temp:
            reason = "mutant"
            mutation(Path(temp), engine, original)
            completed += 1
            reason = "brands"
            brands(Path(temp), engine)
            completed += 2
        condition = "complete"
        reason = "all outputs and controls matched"
    finally:
        print(f"{engine} expected={expected} completed={completed} snapshots={snapshots} "
              f"rows={rows} {condition} reason={reason}", flush=True)


if __name__ == "__main__":
    main()
