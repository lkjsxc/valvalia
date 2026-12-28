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
