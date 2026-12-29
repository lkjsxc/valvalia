"""Check every prefix and counter before exposing any interval."""
from collections import Counter
from itertools import takewhile
from socket import gethostname

from oracle import parse
from reference import Model, edges, components, granted


def receipt(block, strategy):
    title, *lines = block.splitlines()
    model = Model()
    previous, old_edges = {}, {}
    inspected = changes = copied = 0
    yield f"case {title} {strategy}"
    for at, line in enumerate(lines, 1):
        answer = model.apply(at, *parse(line))
        graph = list(edges(model.requests))
        counts = Counter(e[2][0] for e in graph)
        for key, q in model.requests.items():
            if strategy != "rebuild" and q == previous.get(key):
                continue
            previous[key] = q.copy()
            copied += len(q)
            inspected += sum(range(len(granted(q)) + 1, len(q) + 1))
            old = old_edges.get(key, [])
            new = [e for e in graph if e[0] == key]
            changes += len(old) + len(new)
            if strategy == "prefix":
                same = takewhile(lambda ab: ab[0] == ab[1], zip(old, new))
                changes -= 2 * sum(1 for _ in same)
            old_edges[key] = new
        for _, r, blocker, held in graph:
            answer += f" {r[2]}{'H' if held else 'Q'}{blocker[2]}"
        answer += " in" + "".join(f" {counts[x]}" for x in model.starts if x in model.active)
        for group, path, _ in components(graph):
            answer += " group " + " ".join(map(str, group))
            answer += " cycle " + " ".join(map(str, path))
        yield answer
    yield f"work {inspected} {changes} {copied}"


def measurements(engine, blocks, outputs, work, compare):
    want = [line for block in blocks for mode in ("rebuild", "replace", "prefix")
            for line in receipt(block, mode)]
    expected = ("\n".join(want) + "\n").encode()
    (work / "profile.expected").write_bytes(expected)
    records = []
    for runner, data in outputs:
        lines = data.decode().splitlines()
        result = ("\n".join(line for line in lines if not line.startswith("ns ")) + "\n").encode()
        compare("profile-" + runner, result, expected)
        for line in lines:
            if line.startswith("case "):
                _, case, variant = line.split()
            if line.startswith("work "):
                _, inspected, changes, copied = line.split()
            if line.startswith("ns "):
                _, update, search = line.split()
                assert int(update) > 0 and int(search) > 0
                records.append(" ".join([runner, case, variant, inspected, changes, copied, update, search]))
    assert len(records) == len(outputs) * len(blocks) * 3
    report = [gethostname(), "runner input variant inspected changes copies update_ns search_ns", *records]
    (work / (engine + ".times")).write_text("\n".join(report) + "\n")
    print("\n".join(report))
