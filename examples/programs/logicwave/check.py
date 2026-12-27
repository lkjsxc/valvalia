"""Run one valvalia engine from the repository root, checking the public streams."""

import os
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
MAIN = (HERE / "main.vva").relative_to(Path.cwd())
CASES = HERE / "cases"


def invoke(engine, source):
    args = [os.environ["VALVALIA_COMPILER"], "run", str(MAIN), "--engine", engine]
    for capability in ("input", "out", "err", "status"):
        args.extend(["--grant", capability])
    result = subprocess.run(args, input=source.encode(), capture_output=True)
    return result.returncode, result.stdout.decode(), result.stderr.decode()


def decode(text):
    """Reject redundant changes and expand a complete vector at each time."""
    lines = text.splitlines()[::-1]
    assert lines.pop() == "$timescale 1 ns $end"
    assert lines.pop() == "$scope module logicwave $end"
    names = {}
    while lines[-1].startswith("$var"):
        var, kind, width, code, name, end = lines.pop().split()
        assert (var, kind, width, end) == ("$var", "wire", "1", "$end")
        assert code == f"v{len(names)}" and name not in names.values()
        names[code] = name
    assert lines.pop() == "$upscope $end"
    assert lines.pop() == "$enddefinitions $end"
    state = {}
    frames = []
    while lines:
        assert lines.pop() == f"#{len(frames)}"
        if not frames:
            assert lines.pop() == "$dumpvars"
        last = -1
        while lines and lines[-1][:1] in ("0", "1"):
            row = lines.pop()
            name = names[row[1:]]
            index = int(row[2:])
            assert index > last
            last = index
            value = int(row[0])
            assert state.get(name) != value, (name, value)
            state[name] = value
        if not frames:
            assert lines.pop() == "$end"
            assert len(state) == len(names)
        frames.append(state.copy())
    return list(names.values()), frames


def explain(nodes, before, after, tick, line, name, expected):
    # Work backwards from the assertion, crossing at most one clock edge.
    output = [f"tick {tick} line {line} assert {name} expected {expected} got {after[name]}"]
    todo = [("post", name)]
    seen = set()
    while todo:
        phase, key = todo.pop()
        if (phase, key) in seen:
            continue
        seen.add((phase, key))
        values = after if phase == "post" else before
        op, args, position = nodes[key]
        message = f"{phase} {key}={values[key]} line {position}"
        if op == "reg" and phase == "post":
            source = args[1]
            message += f" sampled pre {source}={before[source]}"
            todo.append(("pre", source))
        elif op == "mux":
            select, low, high = args
            todo.extend([(phase, high if values[select] else low), (phase, select)])
        elif op in {"and", "or", "xor", "not"}:
            todo.extend((phase, arg) for arg in reversed(args))
        output.append(message)
    return "\n".join(output) + "\n"


def oracle(source):
    nodes, inputs, registers = {}, {}, {}
    samples = []
    for line, row in enumerate(source.splitlines(), 1):
        if not row.strip():
            continue
        op, name, *args = row.split()
        if op == "tick":
            samples.append((name, []))
        elif op == "assert":
            samples[-1][1].append((line, name, int(args[0])))
        else:
            nodes[name] = (op, args, line)
            if op == "input":
                inputs[name] = 0
            if op == "reg":
                registers[name] = int(args[0])

    def phase():
        memo = {**inputs, **registers}

        def value(key):
            if key not in memo:
                op, args, _ = nodes[key]
                if op == "const":
                    bit = int(args[0])
                elif op == "not":
                    bit = int(not value(args[0]))
                elif op == "mux":
                    bit = value(args[2] if value(args[0]) else args[1])
                else:
                    a, b = map(value, args)
                    bit = {"and": min(a, b), "or": max(a, b), "xor": int(a != b)}[op]
                memo[key] = bit
            return memo[key]

        return {name: value(name) for name in nodes}

    frames = [phase()]
    failure = ""
    for tick, (vector, assertions) in enumerate(samples, 1):
        inputs = dict(zip(inputs, map(int, vector.replace("-", "")), strict=True))
        before = phase()
        registers = {key: before[nodes[key][1][1]] for key in registers}
        after = phase()
        frames.append(after)
        for line, key, expected in assertions:
            if not failure and after[key] != expected:
                failure = explain(nodes, before, after, tick, line, key, expected)
    return list(nodes), frames, failure


def compare(source, result):
    names, frames, failure = oracle(source)
    status, output, errors = result
    assert status in (0, 1) and output, result
    declared, observed = decode(output)
    assert declared == names, declared
    assert len(observed) == len(frames), len(observed)
    for time, (actual, expected) in enumerate(zip(observed, frames)):
        assert actual == expected, (time, actual, expected)
    assert (status, errors) == (int(bool(failure)), failure), (status, errors, failure)
    return len(frames), len(names) * len(frames)


def cycle(source, result):
    status, output, errors = result
    assert status == 2 and not output, result
    match = re.fullmatch(r"line (\d+) cycle (\w+(?: -> \w+)+)\n", errors)
    assert match, errors
    path = match[2].split(" -> ")
    assert path[0] == path[-1] and len(set(path[:-1])) == len(path) - 1
    rows = [row.split() for row in source.splitlines()]
    assert rows[int(match[1]) - 1][1] == path[0]
    gates = {name: args for op, name, *args in rows if op in {"and", "or", "xor", "not", "mux"}}
    for start, end in zip(path, path[1:]):
        assert start in gates[end], (start, end, errors)


def fixture(name):
    return (CASES / f"{name}.txt").read_text()


def main(engine):
    valid = {name: fixture(name) for name in ("swap", "counter", "feedback", "trace")}
    rows = valid["counter"].splitlines()
    valid["permuted"] = "\n".join(rows[5::-1] + rows[6:])
    valid["initial"] = "\nnot inverted i\r\ninput\ti\n"
    regs = "".join(f"reg r{i} {i % 2} r{(i+1) % 16}\n" for i in range(16))
    wires = regs + "".join(f"not w{i} r{i % 16}\n" for i in range(48))
    valid["limits"] = wires + "tick -\n" * 128
    cycles = [fixture("cycle"), "not loop loop\n"]
    invalid = [
        ("input a\nconst a 1", "line 2 duplicate a first line 1"),
        ("reg q 0 missing", "line 1 unknown wire missing"),
        ("const c 1\ntick -\nassert z 0", "line 3 unknown wire z"),
        ("input a\ninput b\ntick 0", "line 3 input width 1 expected 2"),
        ("input a\ntick z", "line 2 expected input bits"),
        ("reg r 2 r", "line 1 expected bit"),
        ("mux a b c", "line 1 mux expects 5 fields, got 4"),
        (wires + "input extra", "line 65 wire limit 64"),
        (regs + "reg extra 0 extra", "line 17 register limit 16"),
        ("input x\n" + "tick 1\n" * 129, "line 130 tick limit 128"),
        (" " * 65537, "line 0 byte limit 65536"),
    ]
    expected = len(valid) + len(cycles) + len(invalid)
    completed = times = bits = 0
    try:
        for case, source in valid.items():
            frames, values = compare(source, invoke(engine, source))
            times += frames
            bits += values
            completed += 1
        for case, source in enumerate(cycles, 1):
            cycle(source, invoke(engine, source))
            completed += 1
        for source, case in invalid:
            result = invoke(engine, source)
            assert result == (2, "", case + "\n"), result
            completed += 1
    except Exception as exc:
        print(f"{engine} failed {completed}/{expected} completed before {case!r} ({exc!r})",
              file=sys.stderr)
        raise
    print(f"{engine} complete {completed}/{expected} batches matched, "
          f"{len(valid)} simulations, {times} timestamps, {bits} values, "
          f"{len(cycles)} cycles and {len(invalid)} invalid batches")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("interpreter", "native"):
        sys.exit("usage: check.py interpreter|native")
    if not __debug__:
        sys.exit("checks require Python assertions")
    main(sys.argv[1])
