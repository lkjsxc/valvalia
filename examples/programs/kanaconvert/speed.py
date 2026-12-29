"""Check both strategies and all counters before presenting conversion timings."""
import argparse
import platform
from check import COSTS, HERE, WORK, command, exhaustive, line, run, show


def workloads():
    shared = "な" * 12
    yield "suffix", [(chr(97+i)+shared, str(i), i % 2, i) for i in range(24)], [
        "+", "a"+shared, "+", "b"+shared, "-", 1, "+", "な"]
    yield "homophones", [("か", str(i), i % 2, i % 5) for i in range(32)], ["+", "かか"]
    yield "erase", [("かき", "柿", 0, 1), ("かみ", "紙", 1, 0)], [
        "+", "な"*20+"かみ", *(["-", 1, "+", "き", "-", 1, "+", "み"] * 4)]
    yield "paste", [(chr(97+i), str(i), i % 2, i) for i in range(16)], [
        "+", "無"*127+"a"+"😀"*128]


def tallies(book, text, start, indexed):
    arcs = {}
    for word, *_ in book:
        node = arcs
        for ch in reversed(word):
            node = node.setdefault(ch, {})
    depth = max(len(w[0]) for w in book)
    comparisons = extensions = 0
    ways = [1]
    for i in range(len(text)):
        end = i+1
        hits = [(end-1, 0)]
        for k, v, c, b in book:
            if len(k) <= end:
                for a, z in zip(k, text[end-len(k):end]):
                    if end > start and not indexed:
                        comparisons += 1
                    if a != z:
                        break
                else:
                    hits.append((end-len(k), c))
        if end > start and indexed:
            node = arcs
            for ch in text[:end][::-1][:depth]:
                keys = sorted(node)
                left, right = 0, len(keys)
                while left < right:
                    mid = (left+right)//2
                    comparisons += 1
                    if keys[mid] < ch:
                        left = mid+1
                    else:
                        right = mid
                comparisons += int(left < len(keys))
                if ch not in node:
                    break
                node = node[ch]
        ending = [0, 0]
        for pos, c in hits:
            ending[c] += ways[pos]
        if end > start:
            extensions += sum(ending)
        ways.append(sum(min(2, x) for x in ending))
    return comparisons, extensions


def expected(book, ops):
    text = output = ""
    stats = [[0]*3, [0]*3]
    for op, value in zip(ops[::2], ops[1::2]):
        old = len(text)
        text = text+value if op == "+" else text[:len(text)-value]
        for indexed in range(2):
            keep = min(old, len(text)) if indexed else 0
            comp, ext = tallies(book, text, keep, indexed)
            stats[indexed][0] += comp
            stats[indexed][1] += ext
            stats[indexed][2] += keep
        output += show(exhaustive(book, text, COSTS), text, COSTS) + "end\n"
    return output.encode(), stats


def verified(who, raw, answers):
    values = []
    for name, (reply, stats) in answers:
        assert raw.startswith(reply), (who, name, raw[:100], reply[:100])
        raw = raw[len(reply):]
        for indexed, method in enumerate(["scan", "index"]):
            row, _, raw = raw.partition(b"\n")
            label, *numbers = row.decode().split()
            c, e, k, n, ns = map(int, numbers)
            assert label == method and n == len(reply) and ns > 0
            assert [c, k] == stats[indexed][::2]
            if who != "rust":
                assert e == stats[indexed][1], (name, e, stats)
            else:
                assert e > 0
            values.append((who, name, method, c, e, k, n, ns))
    assert not raw
    return values


def main(engine):
    cases = list(workloads())
    data = b"".join(line("", book, COSTS, *ops)[1:]+b"\n" for _, book, ops in cases)
    (WORK / "speed.tsv").write_bytes(data)
    answers = [(name, expected(book, ops)) for name, book, ops in cases]
    rust = WORK / "speed-rust"
    run(["rustc", "--edition=2021", "-O", HERE / "model.rs", "-o", rust])
    commands = [("rust", [rust, "--speed"]), (engine, command(
        "run", HERE / "speed.vva", "--engine", engine, "--grant", "input",
        "--grant", "out", "--grant", "clock"))]
    results = []
    for who, cmd in commands:
        raw = run(cmd, data)
        (WORK / f"speed-{who}.txt").write_bytes(raw)
        results += verified(who, raw, answers)
    assert len(results) == 16
    print("host", platform.node(), platform.machine())
    print("engine workload search comparisons extensions retained bytes ns")
    for row in results:
        print(*row)
    print("expected 16 completed 16 results 16 complete")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["native", "interpreter"])
    main(parser.parse_args().engine)
