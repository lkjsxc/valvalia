"""Compare the real entry with a finite graph of PCs and immutable byte tuples."""

import itertools
import os
import shutil
import subprocess
import sys
import tempfile
from collections import deque
from dataclasses import dataclass
from pathlib import Path

HERE = Path("examples/programs/pipestall")


@dataclass(frozen=True)
class Model:
    names: tuple
    caps: tuple
    programs: tuple

    def start(self):
        return (0,) * len(self.programs), ((),) * len(self.names), frozenset()

    def instruction(self, state, worker):
        pc, queues, closed = state
        if pc[worker] == len(self.programs[worker]):
            return None, "done"
        op = self.programs[worker][pc[worker]]
        verb, channel, _ = op
        if verb == "recv" and not queues[channel] and channel not in closed:
            return op, "empty"
        if verb == "send" and len(queues[channel]) == self.caps[channel]:
            return op, "full"
        return op, "ready"

    def advance(self, state, worker, op):
        pc, queues, closed = state
        verb, channel, value = op
        before = queues[channel]
        after = before
        event = f"{worker} {verb} {self.names[channel]}"
        mismatch = False
        if verb == "close":
            closed = closed | {channel}
        elif verb == "send":
            after = before + (int(value),)
            event += f" {value}"
        else:
            got = str(before[0]) if before else "eof"
            after = before[1:]
            event += f" {value} {got}"
            mismatch = got != value
        queues = queues[:channel] + (after,) + queues[channel + 1:]
        pc = pc[:worker] + (pc[worker] + 1,) + pc[worker + 1:]
        return (pc, queues, closed), mismatch, event

    def status(self, state):
        workers = [self.instruction(state, i)[1] for i in range(len(self.programs))]
        if "ready" in workers:
            return "prefix"
        return "complete" if set(workers) == {"done"} else "stuck"

    def solve(self, limit):
        start = self.start()
        seen = {start}
        todo = deque([(start, "")])
        if self.status(start) == "stuck":
            return "stuck", ""
        while todo:
            state, path = todo.popleft()
            for i in range(len(self.programs)):
                op, reason = self.instruction(state, i)
                if reason != "ready":
                    continue
                child, wrong, _ = self.advance(state, i, op)
                if wrong:
                    return "mismatch", path + str(i)
                if child in seen:
                    continue
                if len(seen) == limit:
                    return "unknown", ""
                seen.add(child)
                if self.status(child) == "stuck":
                    return "stuck", path + str(i)
                todo.append((child, path + str(i)))
        return "complete", ""

    def repair(self, limit):
        vectors = itertools.product(*(range(c, 4) for c in self.caps))
        for v in sorted(vectors, key=lambda x: (sum(x), x)):
            if sum(v) - sum(self.caps) > 2:
                break
            result, _ = Model(self.names, v, self.programs).solve(limit)
            if result == "unknown":
                return "unknown"
            if result == "complete":
                return str(list(v))
        return "none"

    def snapshot(self, state):
        _, queues, closed = state
        fields = []
        for i, name in enumerate(self.names):
            flag = "closed" if i in closed else "open"
            fields.append(f"{name}={flag}{list(queues[i])}")
        for i in range(len(self.programs)):
            op, reason = self.instruction(state, i)
            if reason in ("empty", "full"):
                reason += f"({self.names[op[1]]})"
            fields.append(f"w{i}={reason}")
        return " ".join(fields)

    def replay(self, path):
        state = self.start()
        lines = ["initial " + self.snapshot(state)]
        for index, choice in enumerate(path):
            i = int(choice)
            op, reason = self.instruction(state, i)
            if reason != "ready":
                suffix = "" if op is None else " " + self.names[op[1]]
                return lines + [f"invalid {index} {i} {reason}{suffix}"]
            state, wrong, event = self.advance(state, i, op)
            lines.append(f"step {event} {self.snapshot(state)}")
            if wrong:
                return lines + [f"end mismatch unused {len(path) - index - 1}"]
        return lines + ["end " + self.status(state)]


def oracle(line):
    header, *sections = line.split("|")
    mode, arg, *fields = header.split()
    names = tuple(fields[::4])
    caps = tuple(map(int, fields[3::4]))
    scripts = []
    for section in sections:
        words = iter(section.split())
        code = []
        for verb in words:
            channel = names.index(next(words))
            code.append((verb, channel, None if verb == "close" else next(words)))
        scripts.append(tuple(code))
    model = Model(names, caps, tuple(scripts))
    if mode == "replay":
        return model.replay("" if arg == "-" else arg)
    limit = int(arg)
    result, path = model.solve(limit)
    if result == "unknown":
        lines = [f"search unknown {limit}"]
    elif result == "complete":
        lines = ["search complete"]
    else:
        lines = [f"search {result} {path or '-'}", *model.replay(path)]
    return lines + ["repair " + model.repair(limit)]


def run(engine, directory, lines):
    proc = subprocess.run(
        [os.environ["VALVALIA_COMPILER"], "run", str(directory / "main.vva"),
         "--engine", engine, "--grant", "input", "--grant", "out"],
        input="\n".join(lines) + "\n", text=True, stdout=subprocess.PIPE, check=True,
    )
    records = proc.stdout.split(".\n")
    if records.pop() or len(records) != len(lines):
        raise AssertionError(f"unexpected record framing or count: {proc.stdout!r}")
    return [record.splitlines() for record in records]


def mutation(engine, line):
    # Only change the priority of the two legal receive cases.
    Path("target").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir="target") as tmp:
        copy = Path(tmp)
        for source in HERE.glob("*.vva"):
            shutil.copyfile(source, copy / source.name)
        fifo = copy / "fifo.vva"
        text = fifo.read_text()
        anchor = "if !q.bytes.is_empty()"
        if text.count(anchor) != 1:
            raise AssertionError("receive branch changed")
        fifo.write_text(text.replace(anchor, "if q.closed { return None; }\n                " + anchor))
        actual, = run(engine, copy, [line])
    expected = [
        "search mismatch 001",
        "initial data=open[] w0=ready w1=empty(data)",
        "step 0 send data 7 data=open[7] w0=ready w1=ready",
        "step 0 close data data=closed[7] w0=done w1=ready",
        "step 1 recv data 7 eof data=closed[7] w0=done w1=ready",
        "end mismatch unused 0",
        "repair none",
    ]
    if actual != expected:
        raise AssertionError(f"wrong mutant observation: {actual!r}")
    print("close-first mutant: mismatch 001, expected 7, got eof, closed[7]")


def check(engine):
    demo = (HERE / "demo.txt").read_text().splitlines()
    valid = demo + (HERE / "cases.txt").read_text().splitlines()
    rejected = (HERE / "rejected.txt").read_text().splitlines()
    lines = valid.copy()
    expected = [oracle(line) for line in valid]
    for row in rejected:
        error, line = row.split(" ", 1)
        lines.append(line)
        expected.append(["error " + error])
    lines.append("search 1 | |" + " " * 2048)
    expected.append(["error Line"])
    total = len(lines) + 1
    passed = 0
    try:
        if len(demo) != 2 or len(valid) != 42 or len(rejected) != 31:
            raise AssertionError("fixture inventory changed")
        if expected[0][0] != "search stuck 01" or expected[0][-1] != "repair [1, 2]":
            raise AssertionError("exchange tie control changed")
        if expected[2] != ["search complete", "repair [1]"]:
            raise AssertionError("buffered-close control changed")
        # The preferred vector is unresolved at 23 states, even though
        # the lexicographically later vector closes at that budget.
        if [case[-1] for case in expected[37:41]] != [
            "repair unknown", "repair [2, 1]", "repair unknown", "repair [1, 2]"
        ]:
            raise AssertionError("budget ordering control changed")
        actual = run(engine, HERE, lines)
        for line, want, got in zip(lines, expected, actual, strict=True):
            if want != got:
                raise AssertionError(f"{line}\nexpected {want}\nobserved {got}")
            passed += 1
        mutation(engine, valid[2])
        passed += 1
    except Exception as error:
        print(f"{engine} expected={total} completed={passed} passed={passed} failed: {error}")
        raise
    print(f"{engine} expected={total} completed={passed} passed={passed} complete "
          f"({len(valid)} oracle, {len(lines)-len(valid)} rejected, 1 mutant)")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("interpreter", "native"):
        raise SystemExit("usage: check.py interpreter|native")
    check(sys.argv[1])
