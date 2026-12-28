"""Checks on the textual form, independent of the compiler's arenas."""
import re

DUMP = re.compile(r"^begin (\w+) (\d+) (\d+)\n(fn .*?\nend\n)result \1 ([^\n]+)\n", re.M | re.S)


def blocks(source):
    result = []
    for row in source.splitlines()[1:-1]:
        op, *args = row.split()
        if op == "block":
            assert int(args[0]) == len(result)
            result.append([])
        else:
            result[-1].append((op, list(map(int, args))))
    return result


def check_ssa(body, size, count, dense):
    code = blocks(body)
    pred = [set() for _ in code]
    for i, block in enumerate(code):
        op, args = block[-1]
        for target in {"br": args[1:], "go": args, "ret": []}[op]:
            pred[target].add(i)
    dom = [{0}] + [set(range(len(code))) for _ in code[1:]]
    while True:
        saved = dom.copy()
        for i in range(1, len(code)):
            dom[i] = {i} | set.intersection(*(dom[p] for p in pred[i]))
        if saved == dom:
            break
    definitions = {0: (0, -1)}
    uses = []
    for b, block in enumerate(code):
        for j, (op, args) in enumerate(block):
            if op in ("go", "br", "ret"):
                assert j == len(block) - 1
                operands = args[:{"go": 0, "br": 1, "ret": 2}[op]]
            else:
                dst, *rest = args
                assert dst not in definitions and 0 < dst < size
                definitions[dst] = b, j
                if op == "phi":
                    assert len(rest) == 2 * len(pred[b]) and set(rest[::2]) == pred[b]
                    uses.extend((p, len(code[p]), v) for p, v in zip(rest[::2], rest[1::2]))
                    continue
                operands = [] if op in ("lit", "in") else rest
            uses.extend((b, j, v) for v in operands)
    assert len(definitions) == count + 1
    if dense:
        assert count + 1 == size
    for b, j, v in uses:
        parent, index = definitions[v]
        assert parent in dom[b] and (b != parent or index < j)


def inspect(name, stage, expected, actual):
    sources = re.findall(r"^source (.+)$", expected, re.M)
    passes = ["ssa", "fold"][:max(0, stage - 4)] + (["common", "dead"] if stage >= 7 else [])
    if stage >= 8:
        passes.append("lower")
    dumps = list(DUMP.finditer(actual))
    assert len(dumps) == len(sources) * len(passes), name
    for i, match in enumerate(dumps):
        label, count, size, body, result = match.groups()
        assert label == passes[i % len(passes)]
        want = sources[i // len(passes)]
        assert result == want, f"{name} {label} expected {want}, got {result}"
        if label == "lower":
            assert "phi " not in body
            assert sum(len(b) - 1 for b in blocks(body)) == int(count)
        else:
            check_ssa(body, int(size), int(count), label == "ssa")
    return DUMP.sub("", actual)


def counts(oracle, run, actual, labels):
    dumps = [d.groups() for d in DUMP.finditer(actual)]
    inputs = "".join(d[3] + "%" for d in dumps if d[0] == "ssa")
    expected = run([oracle, "counts"], inputs).split()
    if len(labels) == 1:
        expected = expected[::3]
    observed = [d[1] for d in dumps if d[0] in labels]
    assert observed == expected, (observed, expected)


RANGES = re.compile(r"^ranges\n(?:live \d+ \d+ \d+\n)*stop\n", re.M)


def intervals(oracle, run, actual, compare):
    inputs = "".join(d[4] + "%" for d in DUMP.finditer(actual) if d[1] == "lower")
    expected = run([oracle, "intervals"], inputs)
    compare("intervals", expected, "".join(RANGES.findall(actual)))
    return RANGES.sub("", actual)


CODE = re.compile(r"^allocation (\d+)\n((?:assign \d+ [rs]\d+\n)*)"
                  r"machine (\d+) (\d+)\n(.*?)^output ([^\n]+)\n", re.M | re.S)


def replay(assembly, slots, original, args):
    regs = {f"r{i}": 0 for i in range(4)}
    frame = {f"s{i}": 0 for i in range(slots)}
    program = []
    for line in assembly.splitlines():
        op, *fields = line.split()
        if op == "label":
            assert int(fields[0]) == len(program)
            program.append([])
        else:
            for field in fields:
                if field.startswith("r"):
                    assert field in regs
                if field.startswith("s"):
                    assert field in frame
            program[-1].append((op, fields))
    pc = 0
    fuel = 10000
    for _ in range(20002):
        if pc < original:
            if not fuel:
                return "fuel"
            fuel -= 1
        for op, fields in program[pc]:
            d = fields[0]
            if op == "go":
                pc = int(d)
                break
            if op == "choose":
                pc = int(fields[0 if flag else 1])
                break
            if op == "ret":
                return f"{regs[d]} {regs[fields[1]]}"
            if op == "test":
                flag = regs[d] != 0
                continue
            a = fields[1]
            if op == "in":
                regs[d] = args[int(a)]
            elif op == "lit":
                regs[d] = int(a)
            elif op == "mov":
                regs[d] = regs[a]
            elif op == "store":
                frame[d] = regs[a]
            elif op == "load":
                regs[d] = frame[a]
            else:
                x, y = regs[a], regs[fields[2]]
                if op == "div":
                    if not y:
                        return "division-by-zero"
                    value = abs(x) // abs(y) * (-1 if (x < 0) != (y < 0) else 1)
                else:
                    value = {"add": x + y, "sub": x - y, "mul": x * y,
                             "eq": x == y, "lt": x < y}[op]
                regs[d] = (value + 2**31) % 2**32 - 2**31
        else:
            raise AssertionError("machine block fell through")
    raise AssertionError("unbounded edge cycle")


def machines(actual, expected):
    args = [list(map(int, line.split()[1:])) for line in expected.splitlines()
            if line.startswith("fn ")]
    outcomes = re.findall(r"^source (.+)$", expected, re.M)
    code = CODE.findall(actual)
    ranges = RANGES.findall(actual)
    assert len(args) == len(code) == len(ranges) == len(outcomes) > 0
    spills = 0
    for machine, live, inputs, want in zip(code, ranges, args, outcomes):
        n, places, slots, original, assembly, result = machine
        locations = {}
        spills += int(n)
        assert int(slots) == int(n) + 4
        for row in places.splitlines():
            _, v, place = row.split()
            assert v not in locations
            assert int(place[1:]) < (4 if place.startswith("r") else int(n))
            locations[v] = place
        occupied = {}
        for row in live.splitlines()[1:-1]:
            _, v, lo, hi = row.split()
            place = locations.pop(v)
            others = occupied.setdefault(place, [])
            assert all(end < int(lo) or int(hi) < start for start, end in others)
            others.append((int(lo), int(hi)))
        assert not locations
        observed = replay(assembly, int(slots), int(original), inputs)
        assert result == observed == want, (inputs, result, observed, want)
    assert spills > 0
    return CODE.sub("", actual)
