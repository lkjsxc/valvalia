"""Compare complete Tide Courier transcripts with an explicit-location model."""
import argparse
import os
import shutil
import subprocess
import tempfile
from collections import deque
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
WORDS = dict(zip("NESWT", ("north", "east", "south", "west", "wait")))
DELTAS = dict(zip(WORDS.values(), ((-1, 0), (0, 1), (1, 0), (0, -1), (0, 0))))
SEPARATOR = "\n--\n"


class State(NamedTuple):
    tick: int
    position: tuple
    parcels: tuple  # Each entry is a square, "hand", or the dock square.


class Model:
    def __init__(self, level):
        self.tiles = {(r, c): t for r, row in enumerate(level.splitlines(), 1)
                      for c, t in enumerate(row, 1)}
        positions = {t: p for p, t in self.tiles.items()}
        self.dock = positions["D"]
        self.names = [t for t in self.tiles.values() if t.islower()]
        self.start = State(0, positions["S"], tuple(positions[t] for t in self.names))

    def won(self, state):
        return all(p == self.dock for p in state.parcels)

    def step(self, state, word):
        dr, dc = DELTAS[word]
        when = state.tick + 1
        pos = state.position[0] + dr, state.position[1] + dc
        tile = self.tiles.get(pos, "#")
        if self.won(state) or tile == "#" or (tile.isdigit() and when % 3 != int(tile)):
            return None
        locations = list(state.parcels)
        if pos == self.dock:
            if "hand" in locations:
                locations[locations.index("hand")] = pos
        elif pos in locations and "hand" not in locations:
            locations[locations.index(pos)] = "hand"
        return State(when, pos, tuple(locations))

    def route(self, start, limit=12000):
        if limit == 0:
            return None, "budget", 0
        queue = deque([(start, "")])
        seen = {start._replace(tick=start.tick % 3)}
        if self.won(start):
            return "", None, 1
        while queue:
            state, path = queue.popleft()
            for symbol, word in WORDS.items():
                child = self.step(state, word)
                if child is None:
                    continue
                key = child._replace(tick=child.tick % 3)
                if key in seen:
                    continue
                if len(seen) == limit:
                    return None, "budget", limit
                seen.add(key)
                if self.won(child):
                    return path + symbol, None, len(seen)
                queue.append((child, path + symbol))
        return None, "unreachable", len(seen)

    def record(self, state, result):
        def letters(at):
            return "".join(n for n, p in zip(self.names, state.parcels) if p == at) or "-"
        r, c = state.position
        return (f"{state.tick} {r} {c} {letters('hand')} {letters(self.dock)} "
                f"{int(self.won(state))} {result}\n")

    def replay(self, commands):
        past = [self.start]
        lines = [self.record(self.start, "start")]
        for number, command in enumerate(commands, 1):
            result = f"invalid {number}"
            if command in DELTAS:
                child = self.step(past[-1], command)
                if child:
                    past.append(child)
                result = "move" if child else "blocked"
            elif command == "undo":
                result = "empty"
                if len(past) > 1:
                    past.pop()
                    result = "undo"
            elif command in ("hint", "solve") or (
                    command.startswith("solve ") and command[6:].isdigit()
                    and int(command[6:]) <= 12000):
                path, error, visited = self.route(past[-1], int(command[6:] or 12000))
                if error:
                    result = f"{error} {number} {visited}"
                elif command == "hint":
                    result = f"hint {path[:1] or '-'} {len(path)}"
                else:
                    result = f"path {path or '-'}"
            lines.append(self.record(past[-1], result))
        return "".join(lines)


def script(level, commands):
    return level + "\n\n" + "\n".join(commands)


def examples():
    for name in ("inlet", "ferry", "delta"):
        level = (HERE / "levels" / f"{name}.txt").read_text().rstrip("\n")
        model = Model(level)
        path, error, _ = model.route(model.start)
        if error or not path:
            raise AssertionError(f"{name} has no playable route")
        commands = ["solve", "hint", *(WORDS[c] for c in path),
                    "hint", "solve", "wait", "undo", "hint", WORDS[path[-1]]]
        if " 1 move\n" not in model.replay(commands):
            raise AssertionError(f"{name} route did not win")
        yield level, commands
    level, actions = (HERE / "demo.txt").read_text().split("\n\n")
    yield level, actions.splitlines()
    for digit, path in enumerate(("TTEEE", "EEE", "TEEE")):
        level = f"S{digit}aD"
        model = Model(level)
        if model.route(model.start)[0] != path:
            raise AssertionError("tide control disagrees")
        yield level, ["east", "undo", "hint", "hint", "solve",
                      *(WORDS[c] for c in path[:-2]), "wait", "east", "east",
                      "undo", "undo", "undo", "solve"]
    yield "SabD", ["solve", "east", "east", "east", "undo", "east", "west",
                    "hint", "east", "undo", "undo", "solve"]
    yield "S.a\n...\nb.D", ["solve", "hint", "south", "solve", "undo", "hint"]
    yield "Sa#D", ["hint", "solve", "east", "solve", "west", "undo"]
    yield "S#D\n0#a", ["solve", "east", "wait", "north", "undo"]
    yield "S1aD", ["east", "wait", "undo", "undo", "solve", "east", "east",
                    "east", "solve", "undo", "hint", "east"]
    yield "S....a\n.####.\n.####.\n.####.\n.####.\n.....D", ["solve", "hint"]
    yield "SaD", ["undo", "jump", "solve -1", "solve +5", "solve 12001",
                  "solve 12000", "", "hint", "east", "east", "west", "undo"]
    yield "SaD", ["wait"] * 48 + ["undo"] * 48


BAD = [
    ("", "empty", 1, 1), ("SaD\n..", "ragged", 2, 3),
    ("SaaD", "duplicate-parcel", 1, 3), ("SabcdD", "parcel-limit", 1, 5),
    ("SSaD", "duplicate-start", 1, 2), ("SDaD", "duplicate-dock", 1, 4),
    ("S3aD", "tile", 1, 2), ("Sa", "missing-dock", 2, 1),
    ("aD", "missing-start", 2, 1), ("SD", "missing-parcel", 2, 1),
    ("S....aD", "width", 1, 7), ("S\n.\n.\na\n.\n.\nD", "height", 7, 1),
]


def suite():
    blocks, logs = [], []
    for level, commands in examples():
        blocks.append(script(level, commands))
        logs.append(Model(level).replay(commands))
    for level, code, r, c in BAD:
        blocks.append(level + "\n\nwait")
        logs.append(f"level {r} {c} {code}\n")
    blocks.append(script("SaD", ["east"] * 97))
    logs.append("commands 97\n")
    yield "direct", SEPARATOR.join(blocks), "".join(logs)

    # The same two scripts run as ordinary calls, interleaved, then with a
    # prefix cancelled while the courier is carrying a parcel after undo.
    left = ("S1aD", ["east", "wait", "east", "east", "undo", "hint", "east"])
    right = ("SabD", ["east", "hint", "east", "east", "undo", "solve",
                      "east", "west", "east", "hint"])
    pair = SEPARATOR.join(script(*case) for case in (left, right))
    a = Model(left[0]).replay(left[1])
    b = Model(right[0]).replay(right[1])
    yield "controls", pair, a + b
    yield "paired", "@pair\n" + pair, a + b
    yield "cancelled", "@cancel 5\n" + pair, Model(left[0]).replay(left[1][:5]) + b

    tiny = ["solve 0", "solve 1", "solve 2", "solve", "east", "solve 1"]
    yield "budget", script("SaD", tiny), Model("SaD").replay(tiny)
    tides = SEPARATOR.join(script(row, ["solve"]) for row in ("S2aD", "S1aD"))
    control = "0 1 1 - - 0 start\n0 1 1 - - 0 path EEE\n"
    prefix = "0 1 1 - - 0 start\n0 1 1 - - 0 "
    yield "phase", tides, prefix + "path TEEE\n" + control
    yield "mutant", tides, prefix + "unreachable 1 1\n" + control


def invoke(compiler, engine, root, data, expected, name):
    result = subprocess.run([compiler, "run", str(root.relative_to(ROOT) / "main.vva"),
                             "--engine", engine, "--grant", "input", "--grant", "out"],
                            cwd=ROOT, input=data.encode(), capture_output=True)
    if result.returncode or result.stderr:
        raise AssertionError(f"{name}: exit {result.returncode}, {result.stderr!r}")
    if result.stdout != expected.encode():
        actual = result.stdout.splitlines(keepends=True)
        wanted = expected.encode().splitlines(keepends=True)
        i = next((i for i, (x, y) in enumerate(zip(actual, wanted)) if x != y),
                 min(len(actual), len(wanted)))
        raise AssertionError(f"{name} line {i+1}: {actual[i:i+1]!r} != {wanted[i:i+1]!r}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=("interpreter", "native"))
    engine = parser.parse_args().engine
    compiler = os.environ["VALVALIA_COMPILER"]
    cases = list(suite())
    completed = results = 0
    try:
        (ROOT / "target").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="tide-", dir=ROOT / "target") as scratch:
            mutant = Path(scratch)
            for file in HERE.glob("*.vva"):
                shutil.copyfile(file, mutant / file.name)
            search = mutant / "search.vva"
            original = search.read_text()
            key = "let phase = state.tick % 3;"
            if original.count(key) != 1:
                raise AssertionError("phase mutation no longer unique")
            search.write_text(original.replace(key, "let phase = 0usize;"))
            for name, data, expected in cases:
                source = mutant if name == "mutant" else HERE
                invoke(compiler, engine, source, data, expected, name)
                results += expected.count("\n")
                completed += 1
                print(f"{name} {expected.count(chr(10))} records", flush=True)
    except Exception as error:
        print(f"{engine} expected={len(cases)} completed={completed} results={results} "
              f"failed {error}", flush=True)
        raise
    print(f"{engine} expected={len(cases)} completed={completed} results={results} "
          "complete exact transcripts and predicted phase mutation")


if __name__ == "__main__":
    main()
