"""Exercise the ordinary Patch Yard entry against complete permutation products."""

import argparse
import os
import shutil
import subprocess
import tempfile
from itertools import combinations, permutations, product
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def load(name):
    return (HERE / f"{name}.txt").read_text()


class Oracle:
    def __init__(self, level):
        lines = level.splitlines()
        _, panels, width = lines[0].split()
        self.panels = "ABCD"[:int(panels)]
        self.digits = "1234"[:int(width)]
        self.fixed = {"A" + d: d for d in self.digits}
        self.links = set()
        for line in lines[1:-1]:
            label, *rows = line.split()
            if label == "fix":
                self.fixed[rows[0][:2]] = rows[0][2]
                continue
            a, b = label
            for x, row in zip(self.digits, rows, strict=True):
                for y, bit in zip(self.digits, row, strict=True):
                    if bit == "1":
                        self.links.add(frozenset((a + x, b + y)))
        self.cells = [p + d for p in self.panels for d in self.digits]
        self.boards = [self.fixed]
        self.active = 0
        self.moves = []
        self.solutions = list(self.solve(self.fixed))
        self.dead = [not self.solutions]

    def solve(self, board):
        # No pruning by links until a complete product has been built.
        for rows in product(permutations(self.digits), repeat=len(self.panels) - 1):
            values = self.digits + "".join("".join(row) for row in rows)
            candidate = dict(zip(self.cells, values, strict=True))
            if not board.items() <= candidate.items():
                continue
            if all(frozenset((a + candidate[a + c], b + candidate[b + c])) in self.links
                   for a, b in combinations(self.panels, 2) for c in self.digits):
                yield candidate

    @property
    def board(self):
        return self.boards[self.active]

    def state(self):
        return "state " + " ".join("".join(self.board.get(p + d, "0") for d in self.digits)
                                   for p in self.panels)

    def replay(self):
        return " ".join(["replay", *self.moves[:self.active]])

    def hint(self):
        if not self.solutions:
            return f"dead {self.dead.index(True)}"
        choices = {}
        for cell in self.cells:
            if cell not in self.board:
                values = sorted({s[cell] for s in self.solutions})
                if len(values) == 1:
                    return f"forced {cell}{values[0]}"
                choices[cell] = "".join(values)
        if not choices:
            return "full"
        cell = next(iter(choices))
        return f"choices {cell} {choices[cell]}"

    def edit(self, move):
        if move == "undo":
            if self.active == 0:
                return "undo"
            self.active -= 1
        elif move == "redo":
            if self.active == len(self.moves):
                return "redo"
            self.active += 1
        else:
            cell, socket = move[:2], move[2:]
            if cell not in self.cells or len(socket) != 1 or socket not in "0" + self.digits:
                return "command"
            if cell in self.fixed:
                return "locked"
            if self.board.get(cell, "0") == socket:
                return "unchanged"
            copy = self.board.copy()
            copy.pop(cell, None)
            if socket != "0":
                p, c = cell
                for (q, d), other in copy.items():
                    if (p == q and socket == other) or (
                        c == d and frozenset((p + socket, q + other)) not in self.links
                    ):
                        return "conflict"
                copy[cell] = socket
            self.moves[self.active:] = [move]
            self.active += 1
            self.boards[self.active:] = [copy]
        self.solutions = list(self.solve(self.board))
        self.dead[self.active:] = [not self.solutions]
        return None

    def answer(self, command, line):
        if command == "count":
            return f"count {len(self.solutions)}"
        if command == "hint":
            return self.hint()
        if command == "replay":
            return self.replay()
        if command.startswith("travel "):
            if len(self.board) < len(self.cells):
                return f"error {line} incomplete"
            _, start, route = command.split()
            if len(route) > 16 or any(p not in self.panels for p in route):
                return f"error {line} route"
            # Resolve once at the start and project every destination directly.
            c = next(c for c in self.digits if self.board[start[0] + c] == start[1])
            return " ".join(["path", start, *(p + self.board[p + c] for p in route)])
        error = self.edit(command)
        return f"error {line} {error}" if error else self.state()


def session(name, level, commands):
    assert len(commands) <= 128
    oracle = Oracle(level)
    records = [oracle.state()]
    for line, command in enumerate(commands, len(level.splitlines()) + 1):
        records.append(oracle.answer(command, line))
    records.append(oracle.replay())
    return name, level + "".join(cmd + "\n" for cmd in commands) + "end\n", records


def trace(moves):
    queries = ["count", "hint", "replay"]
    return queries + [cmd for move in moves.split() for cmd in [move, *queries]]


def routes(name, level, total):
    oracle = Oracle(level)
    assert len(oracle.solutions) == total
    solved = oracle.solutions[0]
    edits = [cell + solved[cell] for cell in oracle.cells if cell not in oracle.fixed]
    trips = [f"travel {p}{s} {q}{r}{p}" for p, q, r in product(oracle.panels, repeat=3)
             for s in oracle.digits]
    prefix = trace(" ".join(edits))
    room = 128 - len(prefix)
    for i in range(0, len(trips), room):
        yield session(f"{name}-routes-{i}", level, prefix + trips[i:i + room])


def controls():
    for name in ("crossed", "straight"):
        yield session(name, load("fixtures/" + name), ["count"])


def cases():
    yield from controls()
    bypass = load("levels/bypass")
    unique = load("levels/turntable")
    junction = load("levels/junction")
    for name, level, count in (("bypass", bypass, 2), ("turntable", unique, 1),
                               ("junction", junction, 4), ("four", load("fixtures/four"), 1)):
        yield from routes(name, level, count)
    yield session("demo", unique, load("demo").splitlines())
    yield session("history", unique, trace(
        "C10 C11 A11 B11 B12 B12 B22 B10 B22 B20 B33 undo undo redo B23 redo B20 B22"))
    yield session("branch", bypass, trace(
        "undo B11 B21 B22 C11 C12 undo B11 redo undo undo B12 redo B11 B10 undo redo"))
    yield session("dead", junction, trace("B11 undo redo B10 C11 B11 undo C10 redo"))
    yield session("impossible", load("fixtures/crossed"), trace("B11 C12 undo B10"))
    open_three = "yard 3 3\nAB 111 111 111\nAC 111 111 111\nBC 111 111 111\nplay\n"
    yield session("all-choices", open_three, trace("B13 B10"))
    later = "yard 3 2\nAB 11 11\nAC 01 10\nBC 11 11\nplay\n"
    yield session("later-forced", later, trace("C12 C21"))
    cycle = "yard 4 2\nAB 11 11\nAC 11 11\nAD 11 11\nBC 10 01\nBD 01 10\nCD 10 01\nplay\n"
    yield session("unsupported-cycle", cycle, ["count", "hint"])
    yield session("bad-moves", bypass, ["travel A1 BC", "D11", "A03", "C13", "B12", "B21",
                                        "C11", "C22", "travel A2 D", "travel A1 " + "B" * 17])
    branch = session("branch-source", bypass, ["B11", "B12", "B10", "B11", "C12", "undo"])
    yield branch
    replay = branch[2][-1].split()[1:]
    yield session("replayed", bypass, replay + ["count", "hint"])
    for name in ("locked", "conflict"):
        yield name, load("fixtures/" + name) + "end\n", [f"error 6 {name}"]
    yield "bad-matrix", "yard 3 2\nAC 10 01\nplay\nend\n", ["error 2 matrix"]
    yield "limit", bypass + "undo\n" * 129 + "end\n", [
        "state 12 00 00", *(f"error {i} undo" for i in range(6, 134)), "error 134 limit", "replay"]
    yield "long", bypass + "end" + " " * 125 + "X\ncount\nend\n", [
        "state 12 00 00", "error 6 length", "replay"]
    yield "zero-fixed", bypass.replace("play", "fix B10\nplay") + "end\n", ["error 5 fix"]
    yield "missing-play", "yard 3 2\nend\n", ["error 2 play"]
    yield "eof", bypass + "count", ["state 12 00 00", "count 2", "replay"]


def run(engine, directory, tests):
    cmd = [os.environ["VALVALIA_COMPILER"], "run", str((directory / "main.vva").relative_to(ROOT)),
           "--engine", engine, "--grant", "input", "--grant", "out"]
    data = "".join(source for _, source, _ in tests)
    result = subprocess.run(cmd, cwd=ROOT, input=data, text=True, capture_output=True, timeout=55)
    if result.returncode or result.stderr:
        raise RuntimeError(f"exit {result.returncode}: {result.stderr[:500]}")
    if not result.stdout.endswith("\n"):
        raise AssertionError("unterminated records")
    return iter(result.stdout.splitlines())


def verify(engine, totals):
    suite = list(cases())
    mutants = list(controls())
    totals["expected"] = len(suite) + len(mutants)
    outputs = run(engine, HERE, suite)
    for tests in (suite, mutants):
        if tests is mutants:
            # Change exactly the direct-link rule, keeping the ordinary entry and inputs.
            target = ROOT / "target"
            target.mkdir(exist_ok=True)
            with tempfile.TemporaryDirectory(dir=target) as tmp:
                scratch = Path(tmp)
                for path in HERE.glob("*.vva"):
                    shutil.copyfile(path, scratch / path.name)
                path = scratch / "links.vva"
                text = path.read_text()
                anchor = "        for c in 0..self.width {"
                assert text.count(anchor) == 1
                path.write_text(text.replace(anchor,
                    "        if a + 1 < b || b + 1 < a { return true; }\n" + anchor))
                outputs = run(engine, scratch, tests)
        for name, _, records in tests:
            if tests is mutants and name == "crossed":
                assert records[1] == "count 0"
                records[1] = "count 1"
            for i, expected in enumerate(records):
                got = next(outputs, None)
                if got != expected:
                    raise AssertionError(f"{name} record {i + 1}: {got!r} != {expected!r}")
                totals["records"] += 1
                totals["trips"] += int(got.startswith("path "))
            totals["completed"] += 1
        if next(outputs, None) is not None:
            raise AssertionError("extra output")
        print(engine, "neighbor-only" if tests is mutants else "original",
              "crossed", tests[0][2][1], "straight", tests[1][2][1])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=("interpreter", "native"))
    engine = parser.parse_args().engine
    totals = dict(expected=0, completed=0, records=0, trips=0)
    try:
        verify(engine, totals)
    except Exception as error:
        print(engine, totals, "failed", error)
        raise
    print(engine, totals, "complete")
