"""Build fixed workloads and check all counters outside the timed region."""
from statistics import median

from oracle import answers, document


def workloads(width=40, groups=10):
    for shape in ("wide", "shared"):
        def path(i):
            middle = ("b", "c", "d", "e")
            if shape == "wide":
                return (f"k{i}", *middle, "hit")
            return ("a", *middle, f"k{i}")

        bindings = {path(i): f"do{i}" for i in range(width)}
        for kind in ("exact", "miss"):
            label = f"{shape}-{kind}"
            words = []
            for i in range(groups):
                sequence = path((17*i+3) % width)
                words.extend(sequence if kind == "exact" else (*sequence[:-1], "miss"))
            keys = list(enumerate(words))
            yield (label, 4, bindings), keys, len(keys) + 6

    yield ("timeout", 4, {("a",): "one", tuple("abc"): "three",
                          tuple("bx"): "pair"}), [(0, "a"), (1, "b"), (6, "a")], 10


def cost(mapping, keys, results):
    """Count comparisons using the earliest certain prefix for each answer.

    Each of the four long streams has disjoint six-key blocks. Only the
    first result of a miss reads ahead. The fifth case has two open paths.
    """
    label, wait, rows = mapping
    words = [key for _, key in keys]
    order = dict.fromkeys(k for seq in rows for k in seq)
    rank = {word: i for i, word in enumerate(order)}
    edges = {}
    for seq in rows:
        for i, word in enumerate(seq):
            edges.setdefault(seq[:i], set()).add(word)

    scan = tree = replayed = peak = 0
    timeouts = set()
    for r in results:
        if r.reason == "timeout":
            timeouts.add(r.time)
        start = r.first-1
        stop = start
        while stop < len(keys):
            if stop > start and keys[stop][0] - keys[stop-1][0] >= wait:
                break
            path = tuple(words[start:stop])
            branches = sorted(edges.get(path, ()), key=rank.get)
            probe = rank.get(words[stop], len(rank))
            while branches:
                tree += 1
                mid = len(branches)//2
                pivot = rank[branches[mid]]
                if probe == pivot:
                    break
                branches = branches[:mid] if probe < pivot else branches[mid+1:]
            stop += 1
            for seq in rows:
                if len(seq) >= stop-start:
                    for key, expected in zip(words[start:stop], seq):
                        scan += 1
                        if key != expected:
                            break
            if tuple(words[start:stop]) not in edges:
                break
        replayed += stop - r.last
        peak = max(peak, stop - start)
    common = [replayed, len(timeouts), len(results), peak]
    return {"tree": [tree, *common], "scan": [scan, *common]}


def check_speed(root, rust, cmd, run, engine, samples=None):
    samples = list(workloads() if samples is None else samples)
    scripts = root / "scripts"
    scripts.write_text("\n.\n".join(document([m], keys, end) for m, keys, end in samples))
    sources = [("Rust", [rust, scripts, "timed"]),
               (engine, [*cmd, "--entry", "timed", "--grant", "timer"])]
    for route, command in sources:
        frames = run(command).split(".\n")
        assert len(frames) == len(samples) + 1 and not frames[-1], frames[:1]
        for (mapping, keys, end), frame in zip(samples, frames):
            name, wait, bindings = mapping
            rows = answers(bindings, wait, keys, end)
            counts = cost(mapping, keys, rows)
            scan, tree, rest = frame.split("\n", 2)
            assert rest == "".join(r.render(name) for r in rows), (route, name, frame)
            for expected, line in [("scan", scan), ("tree", tree)]:
                kind, *raw = line.split()
                assert kind == expected and len(raw) == 8, line
                counters = list(map(int, raw[:5]))
                ns = list(map(int, raw[5:]))
                assert counters == counts[kind], (name, kind, counters, counts)
                assert min(ns) > 0
                print("SPEED", route, name, kind, *counters, "ns", *ns,
                      "median", median(ns), flush=True)
