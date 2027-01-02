"""The wrong-distance decoder must succeed at the correct length with wrong bytes."""
from pathlib import Path
import sys

from check import Checks, commands, compare, interpreter, run
from corpus import HERE, digest, generated, require


def files():
    for path in sorted(HERE.glob("*.vva")):
        data = path.read_bytes()
        if path.name == "puff.vva":
            target = b"let start = self.written - distance;"
            require(data.count(target) == 1, "match copy changed")
            data = data.replace(target, b"let start = self.written - 1;")
        yield path.name, data
    yield "LICENSE", (HERE / "LICENSE").read_bytes()


def exercise(build, checks):
    source = build / "mutant"
    require({path.name for path in source.iterdir()} == {name for name, _ in files()},
            "unexpected mutant files")
    for name, data in files():
        require((source / name).read_bytes() == data, f"unexpected mutant source {name}")
    case = next(case for case in generated() if case.name == "wrong-distance")
    routes = commands(build)
    correct, _ = run(routes["C"] + ["-w"], case.raw)
    require(correct[0] == 0 and correct[1] == b"ABC" * 128, "wrong reference output")
    wrong = {"native": [build / "mutant-native"], "interpreter": interpreter(source)}
    differences = []
    for route, command in wrong.items():
        twin, _ = run(routes[route] + ["-w"], case.raw)
        compare(f"{route} passing twin", twin, correct)
        checks.done += 1
        result, _ = run(command + ["-w"], case.raw)
        code, data, error = result
        require(code == 0 and len(data) == 384 and error == correct[2],
                f"{route} mutant must preserve status, length and diagnostics")
        try:
            compare(f"{route} wrong distance", result, correct)
        except ValueError as mismatch:
            print(f"caught {mismatch}, SHA-256 {digest(data)}")
            differences.append(data)
            checks.done += 1
        else:
            raise ValueError(f"{route} accepted the wrong copy")
    require(differences[0] == differences[1], "engines disagree on the mutant")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("prepare", "check"):
        raise SystemExit("usage: python3 mutant.py prepare|check BUILD")
    build = Path(sys.argv[2]).resolve()
    if sys.argv[1] == "prepare":
        source = build / "mutant"
        source.mkdir()
        for name, data in files():
            (source / name).write_bytes(data)
    else:
        with Checks("twin and mutant comparisons", 4) as checks:
            exercise(build, checks)
